"""Build a timed soundtrack and English captions from recorded narration cues.

Run with Python, NumPy, PyTorch, openai-whisper and FFmpeg. An installed local
Whisper checkpoint supplies word boundaries for the exact text in script.json.
"""

import argparse
from difflib import SequenceMatcher
import fcntl
import hashlib
from functools import lru_cache
import json
import math
import os
from pathlib import Path
import re
import tempfile
import wave

try:
    import numpy as np
    import torch
    import whisper
    from whisper.audio import N_FRAMES, SAMPLE_RATE
    from whisper.timing import find_alignment
except ImportError as exc:
    raise SystemExit("Run prepare_audio.py with NumPy, PyTorch and openai-whisper installed.") from exc

from master import FPS, packet_hash, probe, run_media, stream


HERE = Path(__file__).resolve().parent
RATE = 48_000
SAMPLES_PER_FRAME = RATE // FPS


def load_script(path):
    cues = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(cues, list) or not cues:
        raise ValueError("Expected a nonempty list of narration cues in script.json")
    scenes = {}
    seen = set()
    chapter_names = set()
    current = None
    for number, cue in enumerate(cues, start=1):
        if not isinstance(cue, dict) or any(
            not isinstance(cue.get(key), str) or not cue[key].strip()
            for key in ("chapter", "title", "id", "text")
        ):
            raise ValueError(f"Cue {number} needs chapter, title, id and text")
        chapter, title, name = cue["chapter"], cue["title"], cue["id"]
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", chapter):
            raise ValueError(f"Invalid chapter ID {chapter!r}. Use letters, digits, hyphens or underscores.")
        if title != title.strip() or len(title.splitlines()) != 1:
            raise ValueError(f"{name}: use a single-line chapter title")
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", name) or name.casefold() in seen:
            raise ValueError(f"Invalid or duplicate cue ID {name!r}")
        if cue["text"] != " ".join(cue["text"].split()):
            raise ValueError(f"{name}: use single spaces in the spoken text")
        if chapter != current:
            if chapter.casefold() in chapter_names:
                raise ValueError(f"Keep cues together and use one spelling for chapter {chapter!r}")
            chapter_names.add(chapter.casefold())
            current = chapter
            scenes[chapter] = {"name": chapter, "title": title, "cues": []}
        if title != scenes[chapter]["title"]:
            raise ValueError(f"{name}: inconsistent title for chapter {chapter!r}")
        scenes[chapter]["cues"].append(cue)
        seen.add(name.casefold())
    return list(scenes.values())


def decode_trimmed(voices, cue):
    recording = voices / (cue["id"] + ".wav")
    audio = recording.read_bytes()
    receipt = voices / ".receipts" / (cue["id"] + ".json")
    if receipt.is_file():
        saved = json.loads(receipt.read_text())
        if (saved.get("text_sha256") != hashlib.sha256(cue["text"].encode()).hexdigest()
                or saved.get("wav_sha256") != hashlib.sha256(audio).hexdigest()):
            raise ValueError(f"{cue['id']}: recording differs from the script or its receipt. Re-record this cue.")
    raw = run_media(
        ["ffmpeg", "-nostdin", "-v", "error", "-i", "pipe:0", "-map", "0:a:0",
         "-f", "s16le", "-ac", "1", "-ar", str(RATE), "pipe:1"],
        input=audio, capture_output=True,
    ).stdout
    pcm = np.frombuffer(raw, dtype="<i2")
    active = np.flatnonzero(np.abs(pcm.astype(np.int32)) > 65)
    if len(active) < .15 * RATE:
        raise ValueError(f"{recording.name}: recording is silent or incomplete")
    first = max(0, int(active[0]) - round(.072 * RATE))
    last = min(len(pcm), int(active[-1]) + round(.11 * RATE) + 1)
    return pcm[first:last]


def word_starts(pcm, text, model, tokenizer):
    raw = run_media(
        ["ffmpeg", "-nostdin", "-v", "error", "-f", "s16le", "-ac", "1", "-ar", str(RATE),
         "-i", "pipe:0", "-f", "f32le", "-ac", "1", "-ar", str(SAMPLE_RATE), "pipe:1"],
        input=pcm.tobytes(), capture_output=True,
    ).stdout
    audio = np.frombuffer(raw, dtype=np.float32).copy()
    return align_window(audio, text, model, tokenizer)


def align_window(audio, text, model, tokenizer):
    if len(audio) > 30 * SAMPLE_RATE:
        # Locate a real spoken boundary before forcing each half into Whisper's
        # 30-second encoder. Timing a cut by word count alone can split speech.
        result = model.transcribe(audio, language="en", word_timestamps=True,
                                  condition_on_previous_text=False, fp16=False, verbose=None, temperature=0)
        heard = [word for segment in result["segments"] for word in segment["words"]]
        expected = text.split()
        def normalized(word):
            return re.sub(r"[^\w]", "", word).casefold()
        matches = SequenceMatcher(None, [normalized(w) for w in expected],
                                  [normalized(w["word"]) for w in heard], autojunk=False)
        choices = []
        for i, j, n in matches.get_matching_blocks():
            for k in range(1, n - 1):
                boundary = (heard[j + k - 1]["end"] + heard[j + k]["start"]) / 2
                sample = round(boundary * SAMPLE_RATE)
                if len(audio) / 5 < sample < len(audio) * 4 / 5:
                    choices.append((abs(len(audio) / 2 - sample), i + k, sample))
        if not choices:
            raise ValueError("No reliable spoken phrase boundary for this long cue; check its text and recording")
        _, split, sample = min(choices)
        left = align_window(audio[:sample], " ".join(expected[:split]), model, tokenizer)
        right = align_window(audio[sample:], " ".join(expected[split:]), model, tokenizer)
        return left + [sample / SAMPLE_RATE + t for t in right]
    mel = whisper.log_mel_spectrogram(audio, n_mels=model.dims.n_mels)
    frames = mel.shape[-1]
    tokens = tokenizer.encode(" " + text)
    aligned = find_alignment(model, tokenizer, tokens, whisper.pad_or_trim(mel, N_FRAMES), frames)
    decoded = "".join(item.word for item in aligned)
    if decoded.strip() != text:
        raise ValueError("Whisper tokenization failed to preserve the source transcript")
    spans = []
    cursor = 0
    for item in aligned:
        spans.append((cursor, cursor + len(item.word), float(item.start)))
        cursor += len(item.word)
    return [next(t for a, b, t in spans if a <= word.start() < b) for word in re.finditer(r"\S+", decoded)]


def subtitle_lines(text):
    if len(text) <= 42:
        return text
    words = text.split()
    splits = [(" ".join(words[:i]), " ".join(words[i:])) for i in range(1, len(words))]
    lines = [(a, b) for a, b in splits if max(len(a), len(b)) <= 42]
    if not lines:
        return None

    def cost(pair):
        a, b = pair
        orphan = a.lower().endswith((" a", " the", " of", " by", " and", " for", " to", " in"))
        return abs(len(a) - len(b)) + 18 * orphan - 10 * a.endswith((",", ".", "?", "!"))

    return "\n".join(min(lines, key=cost))


def phrase_list(text, starts, duration):
    words = text.split()
    n = len(words)

    @lru_cache(maxsize=None)
    def best(i):
        if i == n:
            return 0, ()
        choices = []
        for j in range(i + 1, n + 1):
            phrase = " ".join(words[i:j])
            if len(phrase) > 85:
                break
            if subtitle_lines(phrase) is None:
                continue
            seconds = (starts[j] if j < n else duration) - (starts[i] if i else 0)
            if seconds < .55 and n > 1:
                continue
            if j == n or words[j - 1].endswith((".", "?", "!")):
                boundary = 0
            elif words[j - 1].endswith((",", ":", ";")):
                boundary = 8
            elif words[j].lower() in {"and", "then", "but", "so", "since", "which", "when", "with", "that"}:
                boundary = 12
            else:
                boundary = 19
            straddles_sentence = bool(re.search(r"[.!?] [A-Z]", phrase))
            cost = (len(phrase) - 52) ** 2 / 155 + boundary + 20 * straddles_sentence
            cost += 8 * max(0, 1.15 - seconds) + 3 * max(0, seconds - 5.5)
            rest, phrases = best(j)
            choices.append((4 + cost + rest, (phrase,) + phrases))
        return min(choices, default=(math.inf, ()))

    _, phrases = best(0)
    if " ".join(phrases) != text:
        raise ValueError("Unable to divide cue into readable captions. Supply caption phrases in the script")
    return phrases


def cue_timings(cue, pcm, model, tokenizer, start):
    text = cue["text"]
    duration = len(pcm) / RATE
    starts = word_starts(pcm, text, model, tokenizer)
    authored = cue.get("captions")
    phrases = authored if authored is not None else phrase_list(text, starts, duration)
    if not isinstance(phrases, (list, tuple)) or not all(isinstance(p, str) and p.strip() for p in phrases):
        raise ValueError("Caption phrases must be a list of nonempty strings")
    if " ".join(" ".join(p.split()) for p in phrases) != text:
        raise ValueError("Caption phrases must preserve every spoken word and its punctuation")
    out = []
    count = 0
    for phrase in phrases:
        stop = count + len(phrase.split())
        a = 0 if count == 0 else starts[count]
        b = duration if stop == len(starts) else starts[stop]
        lines = phrase if "\n" in phrase else subtitle_lines(phrase)
        if not lines or len(lines.splitlines()) > 2 or max(len(line) for line in lines.splitlines()) > 42:
            raise ValueError(f"Caption needs a shorter phrase: {phrase}")
        if not (0 <= a < b <= duration):
            raise ValueError(f"Could not align caption to speech: {phrase}")
        out.append({"start": round(start + a, 6), "end": round(start + b, 6), "text": lines})
        count = stop
    boundaries = [0.0, *starts[1:], duration]
    words = [{"text": word, "start": round(start + a, 6), "end": round(start + b, 6)}
             for word, a, b in zip(text.split(), boundaries, boundaries[1:])]
    return out, words


def build_timeline(scenes, voices, wav_path, model, tokenizer):
    plan = {"fps": FPS, "frames": 0, "duration": 0.0, "scenes": []}
    with wave.open(str(wav_path), "wb") as wav:
        wav.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
        for scene_index, scene in enumerate(scenes):
            content = bytearray(round(.32 * RATE) * 2)
            ready = []
            for i, cue in enumerate(scene["cues"]):
                if i:
                    content.extend(bytes(round(.28 * RATE) * 2))
                start = len(content) / (2 * RATE)
                pcm = decode_trimmed(voices, cue)
                try:
                    captions, words = cue_timings(cue, pcm, model, tokenizer, start)
                except ValueError as error:
                    raise ValueError(f"{cue['id']}: {error}") from error
                content.extend(pcm.tobytes())
                ready.append({"id": cue["id"], "text": cue["text"], "start": round(start, 9),
                              "end": round(len(content) / (2 * RATE), 9), "captions": captions,
                              "words": words})
                print(f"Aligned {cue['id']} ({len(pcm) / RATE:.2f}s)", flush=True)
            tail = 1.35 if scene_index == len(scenes) - 1 else .59
            content.extend(bytes(round(tail * RATE) * 2))
            frames = math.ceil(len(content) / (2 * SAMPLES_PER_FRAME))
            content.extend(bytes(frames * SAMPLES_PER_FRAME * 2 - len(content)))
            wav.writeframesraw(content)
            plan["scenes"].append({"name": scene["name"], "title": scene["title"],
                                   "start_frame": plan["frames"], "frames": frames,
                                   "duration": frames / FPS, "cues": ready})
            plan["frames"] += frames
    plan["duration"] = plan["frames"] / FPS
    return plan


def normalize(path, frames, destination):
    settings = "loudnorm=I=-16.5:TP=-1.7:LRA=14"
    meter = run_media(["ffmpeg", "-nostdin", "-hide_banner", "-nostats", "-i", path,
                            "-af", settings + ":print_format=json", "-f", "null", "-"],
                           text=True, capture_output=True)
    values = json.loads(re.findall(r"\{[^{}]+\}", meter.stderr)[-1])
    fields = {"measured_I": "input_i", "measured_TP": "input_tp", "measured_LRA": "input_lra",
              "measured_thresh": "input_thresh", "offset": "target_offset"}
    if any(not math.isfinite(float(values[key])) for key in fields.values()):
        raise ValueError("Narration is too quiet to measure")
    loudnorm = ":".join([settings, *[f"{name}={values[key]}" for name, key in fields.items()],
                         "linear=true"])
    samples = frames * SAMPLES_PER_FRAME
    audio_filter = f"{loudnorm},aresample={RATE},apad,atrim=end_sample={samples},asetpts=N/SR/TB"
    run_media(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", path, "-af", audio_filter,
                    "-ac", "1", "-ar", str(RATE), "-c:a", "aac", "-b:a", "160k",
                    "-movie_timescale", str(RATE), "-movflags", "+faststart", destination])
    audio = stream(probe(destination), "audio")
    if (audio["start_pts"] != 0 or audio["time_base"] != f"1/{RATE}"
            or audio["duration_ts"] != samples):
        raise ValueError("AAC track has different start or duration than the narration timeline")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--script", type=Path, default=HERE / "script.json")
    parser.add_argument("--voices", type=Path, default=HERE / "voice")
    parser.add_argument("--out-dir", type=Path, default=HERE)
    parser.add_argument("--whisper-model", type=Path, default=Path.home() / ".cache/whisper/base.pt")
    args = parser.parse_args()
    script_hash = hashlib.sha256(args.script.read_bytes()).hexdigest()
    scenes = load_script(args.script)
    missing = [c["id"] for s in scenes for c in s["cues"] if not (args.voices / (c["id"] + ".wav")).is_file()]
    if missing:
        parser.error("Missing Fish recordings: " + ", ".join(missing))
    if not args.whisper_model.is_file():
        parser.error("Supply the path to a local OpenAI Whisper checkpoint with --whisper-model")
    args.out_dir.mkdir(parents=True, exist_ok=True)
    with (args.out_dir / ".prepare-audio.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        torch.set_num_threads(2)
        model = whisper.load_model(str(args.whisper_model), device="cpu")
        tokenizer = whisper.tokenizer.get_tokenizer(model.is_multilingual, num_languages=model.num_languages,
                                                  language="en", task="transcribe")
        with tempfile.TemporaryDirectory(prefix=".audio-", dir=args.out_dir) as temp:
            stage = Path(temp)
            wav = stage / "mix.wav"
            plan = build_timeline(scenes, args.voices, wav, model, tokenizer)
            m4a = stage / "narration.m4a"
            normalize(wav, plan["frames"], m4a)
            if hashlib.sha256(args.script.read_bytes()).hexdigest() != script_hash:
                raise ValueError("Script changed during alignment. Rerun prepare_audio.py.")
            plan["script_sha256"] = script_hash
            plan["aac_packet_hash"] = packet_hash(m4a, "0:a:0")
            timeline = stage / "timeline.json"
            timeline.write_text(json.dumps(plan, indent=2, ensure_ascii=False) + "\n")
            os.replace(m4a, args.out_dir / m4a.name)
            os.replace(timeline, args.out_dir / timeline.name)
    print(f"Saved {plan['frames']:,} frames of narration and caption timing ({plan['duration']:.3f}s)")


if __name__ == "__main__":
    main()
