"""Record narration with Fish S2 Pro. Reuse takes when text, voice, and model match."""

import argparse
from contextlib import contextmanager
import fcntl
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import tempfile
import wave

HERE = Path(__file__).resolve().parent
REFERENCE = HERE / "narrator.wav"
REFERENCE_TEXT = (
    "Imagine a world with just three states. Move, and you earn one point. "
    "Stay where you are, and you earn zero."
)
RATE = 44100


def file_hash(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def read_cues(path):
    rows = json.loads(path.read_text())
    if not isinstance(rows, list) or not rows:
        raise ValueError("The script must contain an ordered, nonempty list of cues.")
    seen = set()
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Each cue must contain id and text.")
        key, text = row.get("id"), row.get("text")
        if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", key):
            raise ValueError(f"Invalid cue ID {key!r}.")
        if key.casefold() in seen:
            raise ValueError(f"Duplicate cue ID {key}.")
        if not isinstance(text, str) or not text.strip():
            raise ValueError(f"Missing text for {key}.")
        seen.add(key.casefold())
    return rows


def pcm(path):
    with wave.open(str(path), "rb") as source:
        if (source.getnchannels(), source.getsampwidth(), source.getframerate()) != (1, 2, RATE):
            raise ValueError(f"{path} must be mono 16-bit PCM at {RATE} Hz.")
        count = source.getnframes()
        data = source.readframes(count)
    if count < RATE // 3 or len(data) != count * 2 or not any(data):
        raise ValueError(f"{path} is empty, silent, or truncated.")
    return data


def model_identity(args):
    if args.cpu_binary:
        if not args.model.is_file() or not args.tokenizer or not args.tokenizer.is_file():
            raise ValueError("For CPU, supply --model <weights.gguf> and --tokenizer <tokenizer.json>.")
        with args.model.open("rb") as source:
            if source.read(4) != b"GGUF":
                raise ValueError(f"Expected a GGUF model at {args.model}.")
        if not args.cpu_binary.is_file() or not os.access(args.cpu_binary, os.X_OK):
            raise ValueError(f"Fish CPU executable missing at {args.cpu_binary}.")
        files = [args.cpu_binary, args.model, args.tokenizer]
    else:
        config = args.model / "config.json"
        if not config.is_file() or json.loads(config.read_text()).get("model_type") != "fish_qwen3_omni":
            raise ValueError(f"Expected local Fish S2 Pro MLX weights in {args.model}.")
        if not all((args.model / p).is_file() for p in ("tokenizer.json", "codec.safetensors")):
            raise ValueError(f"Fish tokenizer or codec missing in {args.model}.")
        if not any(args.model.glob("model*.safetensors")):
            raise ValueError(f"Fish language model weights missing in {args.model}.")
        files = sorted([*args.model.glob("*.safetensors"), *args.model.glob("*.json")])
    return sha256("".join(file_hash(p) for p in files).encode()).hexdigest()


def mlx_recorder(model_path, reference):
    try:
        import mlx.core as mx
        import numpy as np
        from mlx_audio.tts.utils import load_model
    except ImportError as error:
        raise ValueError(f"Fish MLX is unavailable in this Python session: {error}") from error

    model = load_model(str(model_path.resolve()))
    if model.sample_rate != RATE:
        raise ValueError(f"Unexpected Fish sample rate {model.sample_rate}.")
    ref = mx.array(np.frombuffer(reference, dtype="<i2").astype(np.float32) / 32768)

    def record(text, ref_text, seed, output):
        mx.random.seed(seed)
        results = model.generate(text=text, ref_audio=ref, ref_text=ref_text, verbose=False)
        chunks = [np.asarray(part.audio.astype(mx.float32)).reshape(-1) for part in results]
        if not chunks:
            raise ValueError("Fish returned no audio.")
        audio = np.concatenate(chunks)
        if not np.isfinite(audio).all() or np.sqrt(np.mean(np.square(audio))) < 0.001:
            raise ValueError("Fish returned invalid or silent audio.")
        with wave.open(str(output), "wb") as dest:
            dest.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
            dest.writeframes(np.rint(np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes())

    return record


@contextmanager
def recording_lock(voices):
    voices.mkdir(parents=True, exist_ok=True)
    with (voices / ".record.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise ValueError(f"Another recorder is writing to {voices}.") from error
        yield


def pending_cues(args, rows, common):
    pending = []
    for cue in rows:
        key, text = cue["id"], cue["text"]
        output = args.voices / (key + ".wav")
        receipt = args.voices / ".receipts" / (key + ".json")
        identity = {**common, "id": key, "text_sha256": sha256(text.encode()).hexdigest()}
        info = json.loads(receipt.read_text()) if receipt.is_file() else {}
        if not isinstance(info, dict) or (output.exists() and info.get("id") != key):
            raise ValueError(f"{output} has no matching recording receipt. Choose another --voices directory or move that WAV.")
        same_input = all(info.get(field) == value for field, value in identity.items())
        matches = same_input and output.is_file() and info.get("wav_sha256") == file_hash(output)
        if not matches or args.retake or args.seed is not None:
            pending.append((cue, output, receipt, identity))
    return pending


def record_cues(args):
    rows = read_cues(args.script)
    unknown = set(args.only) - {row["id"] for row in rows}
    if unknown:
        raise ValueError(f"Unknown cue IDs: {', '.join(sorted(unknown))}.")
    rows = [row for row in rows if not args.only or row["id"] in args.only]
    reference = pcm(args.reference)
    common = {
        "engine": "Fish S2 Pro / " + ("s2.cpp" if args.cpu_binary else "mlx-audio"),
        "model_sha256": model_identity(args),
        "reference_sha256": file_hash(args.reference),
        "reference_text_sha256": sha256(args.reference_text.encode()).hexdigest(),
    }
    pending = pending_cues(args, rows, common)
    print(f"{len(rows) - len(pending)}/{len(rows)} cues ready.", flush=True)
    if args.check:
        print("Pending:", ", ".join(row["id"] for row, *_ in pending) or "none")
        return
    if not pending:
        return
    record = None if args.cpu_binary else mlx_recorder(args.model, reference)
    (args.voices / ".receipts").mkdir(exist_ok=True)
    for i, (cue, output, receipt, identity) in enumerate(pending, 1):
        print(f"[{i}/{len(pending)}] Recording {cue['id']}", flush=True)
        with tempfile.TemporaryDirectory(dir=args.voices, prefix=".record-") as tmp:
            wav = Path(tmp) / "take.wav"
            seed = None
            if args.cpu_binary:
                raw = Path(tmp) / "fish.wav"
                subprocess.run([str(args.cpu_binary.resolve()), "--model", str(args.model),
                                "--tokenizer", str(args.tokenizer), "--gpu-layers", "0", "--codec-cpu",
                                "--threads", "4", "--prompt-audio", str(args.reference),
                                "--prompt-text", args.reference_text, "--text", cue["text"], "--output", str(raw)], check=True)
                subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-i", str(raw), "-ac", "1",
                                "-ar", str(RATE), "-c:a", "pcm_s16le", str(wav)], check=True)
            else:
                seed = args.seed if args.seed is not None else secrets.randbits(32)
                record(cue["text"], args.reference_text, seed, wav)
            pcm(wav)
            info = {**identity, "wav_sha256": file_hash(wav), "seed": seed}
            marker = Path(tmp) / "receipt.json"
            marker.write_text(json.dumps(info, indent=2) + "\n")
            # A crash between these renames leaves a stale receipt that the next run can repair.
            marker.replace(receipt)
            wav.replace(output)
    print("Recording complete.", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--script", type=Path, default=HERE / "script.json")
    parser.add_argument("--voices", type=Path, default=HERE / "voice")
    parser.add_argument("--model", type=Path, default=os.environ.get("FISH_MODEL"), help="local MLX model directory or CPU GGUF")
    parser.add_argument("--reference", type=Path, default=REFERENCE, help="mono 44.1 kHz PCM16 WAV")
    parser.add_argument("--reference-text", help="exact transcript of a custom reference")
    parser.add_argument("--cpu-binary", type=Path, default=os.environ.get("FISH_CPU_BINARY"), help="local s2.cpp CLI")
    parser.add_argument("--tokenizer", type=Path, default=os.environ.get("FISH_TOKENIZER"), help="tokenizer.json for CPU")
    parser.add_argument("--only", action="append", default=[], metavar="ID")
    parser.add_argument("--retake", action="store_true", help="regenerate the selected cues")
    parser.add_argument("--seed", type=int, help="retake selected MLX cues with this unsigned 32-bit seed")
    parser.add_argument("--check", action="store_true", help="inspect receipts without loading Fish or writing files")
    args = parser.parse_args()
    if not args.model:
        parser.error("Supply --model or set FISH_MODEL.")
    if args.reference_text is None and args.reference.resolve() == REFERENCE.resolve():
        args.reference_text = REFERENCE_TEXT
    if not args.reference_text or not args.reference_text.strip():
        parser.error("Supply --reference-text for the chosen narrator WAV.")
    if (args.retake or args.seed is not None) and not args.only:
        parser.error("Choose the cue to retake with --only ID.")
    if args.seed is not None and (args.cpu_binary or not 0 <= args.seed < 2**32):
        parser.error("--seed requires the MLX backend and an unsigned 32-bit integer.")
    try:
        if args.check:
            record_cues(args)
        else:
            with recording_lock(args.voices):
                record_cues(args)
    except (OSError, ValueError, EOFError, wave.Error, subprocess.CalledProcessError) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")


if __name__ == "__main__":
    main()
