"""Render narrated ManimGL chapters at 48 fps."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from functools import partial
import json
import keyword
from pathlib import Path
import re
import subprocess
import sys
import tempfile


HERE = Path(__file__).resolve().parent


def render(name, *, size, directory):
    output = directory / f"{name}.mp4"
    subprocess.run([
        sys.executable, "-B", HERE / "cpu_render.py", name,
        "--size", size, "--fps", "48", "--out", output,
    ], cwd=HERE, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("chapters", nargs="*", help="render individual silent chapter clips")
    parser.add_argument("--preview", action="store_true", help="render at 960×540 instead of 3840×2160")
    parser.add_argument("--output", type=Path, help="destination for the complete narrated MP4")
    parser.add_argument("--jobs", type=int, default=1, help="number of chapters to render concurrently")
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    if args.output and args.chapters:
        parser.error("--output applies to a complete narrated film; omit chapter names")
    plan = json.loads((HERE / "timeline.json").read_text())
    names = [scene["name"] for scene in plan["scenes"]]
    if (not names or len(names) != len({n.casefold() for n in names})
            or any(not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", n) or keyword.iskeyword(n) for n in names)):
        parser.error("Use distinct chapter names that are valid ASCII Python identifiers.")
    if plan["fps"] != 48 or len(args.chapters) != len(set(args.chapters)) or not set(args.chapters) <= set(names):
        parser.error("Use a 48 fps timeline and choose distinct chapters from " + ", ".join(names))
    size = "960x540" if args.preview else "3840x2160"
    quality = "preview" if args.preview else "final"
    if args.chapters:
        directory = HERE / "renders" / quality
        directory.mkdir(parents=True, exist_ok=True)
        with ThreadPoolExecutor(max_workers=args.jobs) as pool:
            list(pool.map(partial(render, size=size, directory=directory), args.chapters))
        return

    output = args.output.resolve() if args.output else HERE / f"{quality}.mp4"
    output.parent.mkdir(parents=True, exist_ok=True)
    # A complete build uses only the clips produced by this invocation.
    with tempfile.TemporaryDirectory(prefix=".chapters-", dir=output.parent) as temp:
        directory = Path(temp)
        with ThreadPoolExecutor(max_workers=args.jobs) as pool:
            list(pool.map(partial(render, size=size, directory=directory), names))
        command = [sys.executable, "-B", HERE / "master.py", "--renders", directory, "--output", output]
        if args.preview:
            command.append("--preview")
        subprocess.run(command, cwd=HERE, check=True)


if __name__ == "__main__":
    main()
