# Record and render a topic

Set `VIDEO_SKILL` to the installed skill directory. In your working directory, choose a new folder for the film.

```sh
mkdir sample-mean &&
  cp -R "$VIDEO_SKILL/assets/studio/." sample-mean/ &&
  cd sample-mean
```

For a revision, work in the existing project folder. Keep the previous export until the replacement passes review.

## Write the example

`script.json` lists cues in playback order. Each has a unique `id`, a short Python identifier in `chapter`, a human-readable chapter `title`, and the exact spoken `text`. Use the same title for all cues in a chapter. An optional `captions` array splits long text into phrases. It must preserve every word and punctuation mark. The bundled example has one chapter named `mean`.

In `scenes.py`, use one function per chapter and register it in `SCENES`. Call `scene.cue(0, "Change six")` to begin an animation when that phrase is spoken in the chapter’s first cue. Choose a phrase that occurs once in that cue. Keep the total animation within the chapter’s recorded duration. The starter renders 2D ManimGL vector objects with Cairo, including shapes, paths, text and groups. Set dot colors with `.set_color(...)` as in the starter. For a different kind of scene, choose a renderer that supports its objects.

## Select local tools

FFmpeg and ffprobe must be on PATH. Set these shell variables to **absolute** paths before running the commands below.

| Variable | What it points to |
| --- | --- |
| `FISH_PYTHON` | Python 3.11+ in the local Fish S2 Pro MLX environment on Apple Silicon |
| `FISH_MODEL` | Local Fish S2 Pro MLX weights directory |
| `ALIGN_PYTHON` | Python with NumPy, PyTorch and `openai-whisper` |
| `MANIM_PYTHON` | Python 3.12 with the packages pinned in `requirements.txt` |

Install the Manim packages into an isolated environment with `uv pip install --python "$MANIM_PYTHON" -r requirements.txt`. Cairo, Pango and FFmpeg are native dependencies. Scenes using LaTeX also need a TeX installation with dvisvgm. Check for local weights before starting a large download.

## Record, align and render

```sh
"$FISH_PYTHON" record.py --model "$FISH_MODEL" --check
"$FISH_PYTHON" record.py --model "$FISH_MODEL" --only mean-1
"$FISH_PYTHON" record.py --model "$FISH_MODEL"
"$ALIGN_PYTHON" prepare_audio.py
"$MANIM_PYTHON" build.py --preview --output preview.mp4
"$MANIM_PYTHON" build.py --output lesson.mp4
```

Replace `mean-1` with the first cue of your lesson. The recorder reuses matching takes in `voice/`. To replace one, use `--only ID --retake`. If the process was interrupted, rerun the same recording command. If Metal is unavailable, the recorder also supports a local Fish S2 Pro `s2.cpp` binary. Use `python3 record.py --cpu-binary /path/to/s2-cli --model /path/to/model.gguf --tokenizer /path/to/tokenizer.json` with the same synthetic reference. Both modes write a WAV per cue.

Listen for wrong words before alignment, particularly negations, decimals and variable names. The aligner matches the *intended* text to timestamps. Its success cannot certify what Fish actually said. To use a different installed Whisper checkpoint, pass `--whisper-model /path/to/model.pt` to `prepare_audio.py`. It writes `narration.m4a` and `timeline.json`.

The preview is 960×540. The final render is native 3840×2160 at 48 fps with AAC audio, chapter markers and selectable English captions. To inspect a single chapter, use `build.py --preview mean` and inspect the silent chapter clip. A full build renders every chapter against the current timeline. After a narration edit, repeat recording and alignment before rendering.

## Deliver

Play the final file with captions on and off. Compare the first and last spoken event of each chapter to the picture, and check a small-screen view for overlap. Keep the script, scene code, build files, recorded cues, soundtrack and timeline with the project. A source ZIP can omit render caches, virtual environments and model weights. Deliver the MP4 link itself.
