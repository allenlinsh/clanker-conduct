"""Assemble the ManimGL chapters against the approved Fish soundtrack."""

import argparse
from fractions import Fraction
import hashlib
import json
import mmap
import os
from pathlib import Path
import shutil
import struct
import sys
import subprocess
import tempfile


HERE = Path(__file__).resolve().parent
NARRATION = HERE / "narration.m4a"
OUTPUT = HERE / "film.mp4"
FPS = 48
TIMESCALE = 48000


def run_media(command, **options):
    program, *arguments = command
    executable = shutil.which(program)
    if not executable:
        raise SystemExit(f"Install FFmpeg and ensure {program} is on PATH.")
    # Use posix_spawn on macOS. Forking after Torch starts its worker threads
    # can abort the child while the OpenMP runtime is initializing.
    return subprocess.run([executable, *map(str, arguments)], check=True,
                          close_fds=sys.platform != "darwin", **options)


def capture(command):
    return run_media(command, stdout=subprocess.PIPE, text=True).stdout


def ffmpeg(*args):
    run_media(["ffmpeg", "-nostdin", "-hide_banner", "-v", "error", "-xerror", "-y", *args])


def probe(path):
    return json.loads(capture(["ffprobe", "-v", "error", "-show_streams",
                               "-show_format", "-show_chapters", "-of", "json", path]))


def stream(info, kind):
    found = [item for item in info["streams"] if item["codec_type"] == kind]
    if len(found) != 1:
        raise ValueError(f"Expected one {kind} stream, received {len(found)}")
    return found[0]


def check_chapters(info, plan):
    chapters = info["chapters"]
    if len(chapters) != len(plan["scenes"]):
        raise ValueError("Chapter count differs from the approved narration")
    for chapter, scene in zip(chapters, plan["scenes"]):
        first = scene["start_frame"] / FPS
        last = first + scene["frames"] / FPS
        if (chapter["tags"]["title"] != scene["title"]
                or abs(float(chapter["start_time"]) - first) > .001
                or abs(float(chapter["end_time"]) - last) > .001):
            raise ValueError(f"Chapter boundary or title differs: {scene['name']}")


def chapter_metadata(plan):
    lines = [";FFMETADATA1"]
    for scene in plan["scenes"]:
        title = scene["title"].replace("\\", "\\\\")
        for char in "#;=\n":
            title = title.replace(char, "\\" + char)
        start = scene["start_frame"]
        lines.extend(["[CHAPTER]", f"TIMEBASE=1/{FPS}", f"START={start}",
                      f"END={start + scene['frames']}", f"title={title}"])
    return "\n".join(lines) + "\n"


def stamp(seconds):
    milliseconds = round(seconds * 1000)
    minutes, remainder = divmod(milliseconds, 60_000)
    hours, minutes = divmod(minutes, 60)
    sec, ms = divmod(remainder, 1000)
    return f"{hours:02}:{minutes:02}:{sec:02},{ms:03}"


def subtitles(plan):
    blocks = []
    for scene in plan["scenes"]:
        offset = scene["start_frame"] / FPS
        for cue in scene["cues"]:
            captions = cue["captions"]
            spoken = " ".join(" ".join(c["text"].split()) for c in captions)
            if spoken != cue["text"]:
                raise ValueError(f"Caption text differs from the script at {cue['id']}")
            for caption in captions:
                start = stamp(offset + caption["start"])
                end = stamp(offset + caption["end"])
                blocks.append(f"{len(blocks) + 1}\n{start} --> {end}\n{caption['text']}")
    return "\n\n".join(blocks) + "\n"


def aligned_clip(source, scene, stage, size):
    video = stream(probe(source), "video")
    if (video["codec_name"] != "h264" or video["pix_fmt"] != "yuv420p"
            or (video["width"], video["height"]) != size
            or Fraction(video["r_frame_rate"]) != FPS):
        raise ValueError(f"{source.name} must be a native {size[0]}×{size[1]} {FPS} fps H.264/yuv420p render")
    total = int(video["nb_frames"])
    expected = scene["frames"]
    if total != expected:
        raise ValueError(f"{source.name} has {total} frames. The timeline needs {expected}. Check its final animation.")
    if Fraction(video["time_base"]) == Fraction(1, TIMESCALE):
        return source
    # The concat demuxer interprets every clip on the first clip's clock.
    target = stage / (scene["name"] + "-remuxed.mp4")
    ffmpeg("-i", source, "-map", "0:v:0", "-an", "-c:v", "copy",
           "-video_track_timescale", TIMESCALE, target)
    return target


def packet_hash(path, selector):
    return capture(["ffmpeg", "-nostdin", "-v", "error", "-i", path, "-map", selector,
                    "-c", "copy", "-f", "hash", "-hash", "sha256", "pipe:1"]).strip()


def select_captions_manually(path):
    # The FFmpeg MOV muxer enables the first timed-text track even when its
    # requested disposition is zero. Clear only track_enabled in its tkhd.
    subtitle = stream(probe(path), "subtitle")
    if not subtitle["disposition"]["default"]:
        return
    track_id = int(subtitle["id"], 0)
    with path.open("r+b") as file, mmap.mmap(file.fileno(), 0) as data:
        def boxes(start, end):
            while start + 8 <= end:
                size, kind = struct.unpack_from(">I4s", data, start)
                header = 8
                if size == 1:
                    size, = struct.unpack_from(">Q", data, start + 8)
                    header = 16
                if size == 0:
                    size = end - start
                if size < header or start + size > end:
                    raise ValueError("Malformed MP4 atom")
                yield kind, start + header, start + size
                start += size

        movie = next((a, b) for kind, a, b in boxes(0, len(data)) if kind == b"moov")
        for kind, a, b in boxes(*movie):
            if kind != b"trak":
                continue
            header = next(p for name, p, _ in boxes(a, b) if name == b"tkhd")
            version = data[header]
            ident, = struct.unpack_from(">I", data, header + (20 if version == 1 else 12))
            if ident == track_id:
                data[header + 3] &= 0xfe
                return
    raise ValueError("Could not locate the caption track header")


def verify(film, source, plan, srt, size):
    info = probe(film)
    video = stream(info, "video")
    audio = stream(info, "audio")
    sub = stream(info, "subtitle")
    if ((video["width"], video["height"], video["pix_fmt"]) != (*size, "yuv420p")
            or any(video.get(field) != "bt709" for field in ("color_space", "color_primaries", "color_transfer"))
            or int(video["nb_frames"]) != plan["frames"]
            or Fraction(video["avg_frame_rate"]) != FPS
            or audio["codec_name"] != "aac"
            or sub["codec_name"] != "mov_text"
            or sub["tags"]["language"] != "eng" or sub["disposition"]["default"]):
        raise ValueError("Final picture, narration, or caption track failed its format check")
    expected_time = Fraction(plan["frames"], FPS)
    for track in (video, audio):
        if track["start_pts"] != 0 or track["duration_ts"] * Fraction(track["time_base"]) != expected_time:
            raise ValueError(f"Incorrect timing for the final {track['codec_type']} stream")
    check_chapters(info, plan)
    pts = capture(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                   "packet=pts", "-of", "csv=p=0", film])
    positions = sorted(int(line.strip().split(",")[0]) for line in pts.splitlines() if line.strip())
    if positions != list(range(0, plan["frames"] * (TIMESCALE // FPS), TIMESCALE // FPS)):
        raise ValueError("Video frame timestamps do not follow the 48 fps animation timeline")
    if packet_hash(film, "0:a:0") != packet_hash(source, "0:a:0"):
        raise ValueError("Compressed narration differs from the approved Fish audio")
    saved_srt = capture(["ffmpeg", "-nostdin", "-v", "error", "-i", film,
                         "-map", "0:s:0", "-f", "srt", "pipe:1"])
    if srt.strip().replace("\r", "") != saved_srt.strip().replace("\r", ""):
        raise ValueError("Caption text or timing changed when writing the master")
    ffmpeg("-i", film, "-map", "0:v:0", "-map", "0:a:0", "-f", "null", "-")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preview", action="store_true", help="expect a native 960×540 preview")
    parser.add_argument("--script", type=Path, default=HERE / "script.json")
    parser.add_argument("--renders", type=Path, default=HERE / "renders")
    parser.add_argument("--source", "--soundtrack", dest="soundtrack", type=Path, default=NARRATION,
                        help="AAC narration produced by prepare_audio.py")
    parser.add_argument("--timeline", type=Path, default=HERE / "timeline.json",
                        help="caption and chapter timings from the same recording")
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    output = args.output.resolve()
    if output in {p.resolve() for p in (args.soundtrack, args.timeline, args.script)}:
        parser.error("Choose a separate path for the output film.")
    plan = json.loads(args.timeline.read_text())
    if hashlib.sha256(args.script.read_bytes()).hexdigest() != plan["script_sha256"]:
        raise ValueError("Script has changed since the soundtrack was prepared. Rerun prepare_audio.py.")
    if plan["fps"] != FPS:
        raise ValueError("Master and timeline frame rates differ")
    donor = probe(args.soundtrack)
    if packet_hash(args.soundtrack, "0:a:0") != plan["aac_packet_hash"]:
        raise ValueError("The narration and timeline came from different builds. Run prepare_audio.py again.")
    donor_audio = stream(donor, "audio")
    if (donor_audio["codec_name"] != "aac" or donor_audio["start_pts"] != 0
            or donor_audio["duration_ts"] * Fraction(donor_audio["time_base"]) != Fraction(plan["frames"], FPS)):
        raise ValueError("Supply the approved AAC narration with its original duration and start time")
    if donor["chapters"]:
        check_chapters(donor, plan)
    srt = subtitles(plan)
    size = (960, 540) if args.preview else (3840, 2160)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent, prefix=".manim-master-") as temp:
        stage = Path(temp)
        captions = stage / "english.srt"
        captions.write_text(srt)
        chapters = stage / "chapters.ffmeta"
        chapters.write_text(chapter_metadata(plan))
        lines = ["ffconcat version 1.0"]
        for i, scene in enumerate(plan["scenes"]):
            source = (args.renders / (scene["name"] + ".mp4")).resolve()
            if source == output:
                parser.error("Choose a different output path from a rendered chapter.")
            part = aligned_clip(source, scene, stage, size)
            link = stage / f"clip-{i:02}.mp4"
            link.symlink_to(part)
            lines += [f"file {link.name}", f"duration {scene['frames'] / FPS:.9f}"]
        manifest = stage / "chapters.ffconcat"
        manifest.write_text("\n".join(lines) + "\n")
        film = stage / "master.mp4"
        ffmpeg("-f", "concat", "-safe", "1", "-i", manifest,
               "-i", args.soundtrack, "-i", captions, "-f", "ffmetadata", "-i", chapters,
               "-map", "0:v:0", "-map", "1:a:0", "-map", "2:s:0", "-map_chapters", "3", "-map_metadata", "1",
               "-c:v", "copy", "-c:a", "copy", "-c:s", "mov_text",
               "-bsf:v", "h264_metadata=colour_primaries=1:transfer_characteristics=1:matrix_coefficients=1",
               "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
               "-metadata:s:s:0", "language=eng", "-metadata:s:s:0", "handler_name=English",
               "-disposition:s:0", "0", "-video_track_timescale", TIMESCALE, "-movie_timescale", TIMESCALE,
               "-movflags", "+faststart+write_colr", film)
        select_captions_manually(film)
        verify(film, args.soundtrack, plan, srt, size)
        os.replace(film, output)
    print(f"Verified {output} ({plan['duration']:.2f}s, {plan['frames']:,} frames)")


if __name__ == "__main__":
    main()
