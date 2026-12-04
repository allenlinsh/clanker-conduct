"""Run a 2D ManimGL scene against one chapter of the recorded narration."""

import json
from pathlib import Path
import re

from manimlib import Scene


HERE = Path(__file__).resolve().parent


def words(phrase):
    return [re.sub(r"[^\w]", "", word.casefold()) for word in phrase.split()]


class Chapter(Scene):
    def hold_to(self, seconds):
        fps = self.camera.fps
        remaining = round(seconds * fps) - round(self.time * fps)
        if remaining > 0:
            self.wait(remaining / fps)

    def cue(self, index, fraction=0):
        """Wait for the beginning, a unique spoken phrase, or a fraction of this cue."""
        cue = self.chapter["cues"][index]
        if isinstance(fraction, str):
            spoken = cue["words"]
            tokens = [words(word["text"])[0] for word in spoken]
            phrase = words(fraction)
            positions = [i for i in range(len(tokens)) if tokens[i:i + len(phrase)] == phrase]
            if len(positions) != 1 or not phrase:
                raise ValueError(f"Choose a unique phrase from {cue['id']}: {fraction!r}")
            start = spoken[positions[0]]["start"]
        else:
            if not 0 <= fraction <= 1:
                raise ValueError("A cue fraction must be between zero and one.")
            start = cue["start"] + fraction * (cue["end"] - cue["start"])
        self.hold_to(start)

    def construct(self):
        self.animate_chapter()
        if round(self.time * self.camera.fps) > self.chapter["frames"]:
            raise ValueError(f"{self.chapter['name']} runs past the end of its narration.")
        self.hold_to(self.chapter["duration"])


def scene_type(name):
    from scenes import SCENES

    plan = json.loads((HERE / "timeline.json").read_text())
    chapter = next((s for s in plan["scenes"] if s["name"] == name), None)
    if chapter is None or name not in SCENES:
        raise ValueError(f"Provide both a narration chapter and a SCENES entry named {name!r}.")
    return type("RecordedChapter", (Chapter,), {"chapter": chapter, "animate_chapter": SCENES[name]})
