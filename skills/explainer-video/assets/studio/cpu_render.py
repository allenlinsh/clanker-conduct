"""Render genuine ManimGL vector animations with an antialiased Cairo surface."""

import argparse
from contextlib import contextmanager
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import weakref

import cairo
import numpy as np

os.environ.setdefault("MPLCONFIGDIR", str(Path(__file__).resolve().parent / ".cache" / "matplotlib"))
# ManimGL parses CLI flags on import. This entry point owns its arguments.
cli = sys.argv[1:]
sys.argv[1:] = []
from manimlib import VMobject
from manimlib.camera.camera_frame import CameraFrame
from manimlib.scene import scene as scene_module

sys.argv[1:] = cli


def field_color(values):
    return tuple(float(v) for v in values)


class Painter:
    def __init__(self, width, height, background):
        self.width, self.height = width, height
        self.surface = cairo.ImageSurface(cairo.FORMAT_RGB24, width, height)
        self.context = self.configure(self.surface)
        self.path_cache = weakref.WeakKeyDictionary()
        self.background = tuple(int(background[n : n + 2], 16) / 255 for n in (1, 3, 5))
        self.scratch = cairo.Context(
            cairo.RecordingSurface(cairo.CONTENT_COLOR_ALPHA, None)
        )

    def configure(self, surface):
        c = cairo.Context(surface)
        c.set_antialias(cairo.ANTIALIAS_BEST)
        c.translate(self.width / 2, self.height / 2)
        c.scale(self.height / 8, -self.height / 8)
        c.set_line_join(cairo.LINE_JOIN_ROUND)
        c.set_line_cap(cairo.LINE_CAP_ROUND)
        c.set_tolerance(0.06)
        return c

    def path(self, leaf):
        points = leaf.get_points()
        geometry = points.tobytes()
        existing = self.path_cache.get(leaf)
        if existing and existing[0] == geometry:
            return existing[1]
        c = self.scratch
        c.new_path()
        for sub in leaf.get_subpaths():
            if len(sub) < 3:
                continue
            c.move_to(*sub[0, :2])
            a, b, e = sub[:-2:2, :2], sub[1::2, :2], sub[2::2, :2]
            left = (a + 2 * b) / 3
            right = (e + 2 * b) / 3
            for l, r, v in zip(left.tolist(), right.tolist(), e.tolist()):
                c.curve_to(*l, *r, *v)
            if np.allclose(sub[0], sub[-1], atol=1e-6, rtol=0):
                c.close_path()
        path = c.copy_path()
        self.path_cache[leaf] = geometry, path
        return path

    def paint_style(self, c, rgba, points):
        if (rgba == rgba[0]).all() or len(rgba) < 2:
            c.set_source_rgba(*field_color(rgba[0]))
            return
        dx, dy = np.ptp(points[:, :2], axis=0)
        axis = int(dy > dx)
        values = points[:, axis]
        lo, hi = float(values.min()), float(values.max())
        if hi - lo < 1e-6:
            c.set_source_rgba(*field_color(rgba[0]))
            return
        grad = (
            cairo.LinearGradient(lo, 0, hi, 0)
            if axis == 0
            else cairo.LinearGradient(0, lo, 0, hi)
        )
        for i in np.linspace(0, len(rgba) - 1, min(16, len(rgba))).astype(int):
            grad.add_color_stop_rgba(float(i) / (len(rgba) - 1), *field_color(rgba[i]))
        c.set_source(grad)

    def draw_leaf(self, c, leaf):
        data = leaf.data
        if len(data) < 3:
            return
        fill = data["fill_rgba"]
        stroke = data["stroke_rgba"]
        widths = data["stroke_width"][:, 0]
        draw_fill = fill[:, 3].max() > 0.001
        draw_stroke = stroke[:, 3].max() > 0.001 and widths.max() > 0.0001
        if not (draw_fill or draw_stroke):
            return
        c.new_path()
        c.append_path(self.path(leaf))
        if leaf.stroke_behind and draw_stroke:
            self.paint_style(c, stroke, leaf.get_points())
            c.set_line_width(float(widths.max()) * 0.01)
            c.stroke_preserve()
        if draw_fill:
            self.paint_style(c, fill, leaf.get_points())
            c.fill_preserve()
        if not leaf.stroke_behind and draw_stroke:
            self.paint_style(c, stroke, leaf.get_points())
            c.set_line_width(float(widths.max()) * 0.01)
            c.stroke()
        c.new_path()

    def leaves(self, objects):
        for top in objects:
            for leaf in top.family_members_with_points():
                if isinstance(leaf, CameraFrame):
                    continue
                if not isinstance(leaf, VMobject):
                    raise ValueError(f"The 2D renderer cannot draw {type(leaf).__name__}. Use vector objects.")
                yield leaf

    def start_animation(self, scene, animations):
        moving = set()
        for a in animations:
            moving.update(a.mobject.get_family())
        for top in scene.mobjects:
            if top.has_updaters():
                moving.update(top.get_family())
        if scene.camera.frame in moving:
            raise ValueError("This 2D renderer has a fixed camera. Animate the diagram or use OpenGL.")
        leaves = list(self.leaves(scene.mobjects))
        cut = next((i for i, leaf in enumerate(leaves) if leaf in moving), len(leaves))
        self.base = cairo.ImageSurface(cairo.FORMAT_RGB24, self.width, self.height)
        c = self.configure(self.base)
        c.set_source_rgb(*self.background)
        c.paint()
        for leaf in leaves[:cut]:
            self.draw_leaf(c, leaf)
        self.static_prefix = set(leaves[:cut])
        self.base.flush()

    def frame(self, scene):
        c = self.context
        c.save()
        c.identity_matrix()
        c.set_source_surface(self.base)
        c.paint()
        c.restore()
        for leaf in self.leaves(scene.mobjects):
            if leaf not in self.static_prefix:
                self.draw_leaf(c, leaf)
        self.surface.flush()
        return self.surface.get_data()


class WriterStub:
    def __init__(self, *args, **kwargs):
        pass

    def has_progress_display(self):
        return False


@contextmanager
def cpu_services(config):
    original_camera, original_writer = scene_module.Camera, scene_module.SceneFileWriter
    scene_module.Camera = lambda **kwargs: SimpleNamespace(
        frame=CameraFrame(), fps=config.fps
    )
    scene_module.SceneFileWriter = WriterStub
    try:
        yield
    finally:
        scene_module.Camera = original_camera
        scene_module.SceneFileWriter = original_writer


class CPUScene:
    """Keep scene organization, animation interpolation and cleanup in ManimGL."""

    def assemble_render_groups(self):
        pass

    def pre_play(self):
        pass

    def post_play(self):
        self.num_plays += 1

    def frame_count(self, length):
        self.nominal += length
        return max(0, round(self.nominal * self.camera.fps) - self.frames)

    def progress_through_animations(self, animations):
        duration = self.get_run_time(animations)
        steps = self.frame_count(duration)
        self.painter.start_animation(self, animations)
        dt = 1 / self.camera.fps
        for i in range(steps):
            t = i * duration / steps
            for a in animations:
                a.update_mobjects(dt if i else 0)
                a.interpolate(min(1.0, t / a.run_time))
            self.update_mobjects(dt if i else 0)
            self.writer.stdin.write(self.painter.frame(self))
            self.frames += 1
            self.time = self.frames * dt

    def wait(self, duration=1, **kwargs):
        steps = self.frame_count(max(0, duration))
        self.update_mobjects(0)
        self.painter.start_animation(self, [])
        if self.should_update_mobjects():
            for i in range(steps):
                self.update_mobjects(1 / self.camera.fps)
                self.writer.stdin.write(self.painter.frame(self))
        else:
            pixel_data = self.painter.frame(self)
            for i in range(steps):
                self.writer.stdin.write(pixel_data)
        self.frames += steps
        self.time = self.frames / self.camera.fps
        self.num_plays += 1


def render(base, cfg):
    cls = type("Cairo" + base.__name__, (CPUScene, base), {})
    with cpu_services(cfg):
        scene = cls()
    scene.frames = 0
    scene.nominal = 0.0
    w, h = map(int, cfg.size.split("x"))
    scene.painter = Painter(w, h, cfg.background)
    cfg.out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        prefix=f".{cfg.out.stem}-", suffix=".mp4", dir=cfg.out.parent, delete=False
    ) as pending:
        temp = Path(pending.name)
    cmd = [
        "ffmpeg",
        "-nostdin",
        "-v",
        "error",
        "-y",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "bgr0",
        "-s",
        cfg.size,
        "-r",
        str(cfg.fps),
        "-i",
        "pipe:0",
        "-an",
        "-c:v",
        "libx264",
        "-threads",
        "3",
        "-preset",
        "veryfast",
        "-crf",
        "16",
        "-pix_fmt",
        "yuv420p",
        "-colorspace",
        "bt709",
        "-color_primaries",
        "bt709",
        "-color_trc",
        "bt709",
        "-vf",
        "scale=out_color_matrix=bt709",
        "-movflags",
        "+faststart",
        str(temp),
    ]
    try:
        with subprocess.Popen(cmd, stdin=subprocess.PIPE) as encoder:
            scene.writer = encoder
            try:
                scene.setup()
                scene.construct()
            finally:
                encoder.stdin.close()
        if encoder.returncode:
            raise RuntimeError(f"ffmpeg exited with {encoder.returncode}")
        if not scene.frames:
            raise RuntimeError("ManimGL rendered no frames")
        temp.replace(cfg.out)
    finally:
        temp.unlink(missing_ok=True)
    print(cfg.out, scene.frames, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("scene")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--fps", type=int, default=48)
    p.add_argument("--size", default="1920x1080")
    p.add_argument("--background", default="#10141c")
    cfg = p.parse_args()
    from film import scene_type

    render(scene_type(cfg.scene), cfg)
