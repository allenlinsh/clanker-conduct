---
name: explainer-video
description: Create or revise a narrated animation that explains a process or works through an example. Deliver a captioned MP4 and editable source.
---

# Explainer videos

Choose one question the viewer should be able to answer. For a course topic, read its lecture or assignment and pick a different example. For a paper, read the relevant figure, method or claim and record the source alongside the script. Distinguish a result the authors measured from a hypothesis they proposed.

## Write for someone seeing this for the first time

- Begin with an object and something that happens to it. Show the inputs, make one change, and let the viewer see its effect. Introduce the technical term when the viewer has something to attach it to.
- Keep names, units, and colors consistent. Say what changed and why. Give a question after a worked example, once the viewer has the information to answer it.
- For example, show two points at 2 and 6 and their midpoint at 4. Move the second point to 10, then move the midpoint to 6. Explain why moving one of two equally weighted points by four moves their mean by two.
- Write for the ear. Speak numbers and symbols as they should sound. Put the calculation or exact notation on screen. Read the narration aloud once and cut sentences that only announce the next scene.

## Produce the film

1. Copy the [starter studio](assets/studio/) into a fresh output folder. For a revision, open the existing project and retain the approved script, takes and scenes wherever they still fit. Follow the [recording and rendering commands](references/production.md).
2. In `script.json`, give each spoken cue a stable ID. Group cues into chapters. In `scenes.py`, implement a visual change for each important step. Synchronize it to the words that describe it. Let the result stay visible long enough to inspect.
3. Record with the included synthetic narrator using local Fish S2 Pro. Listen to the example's numbers, names and pauses before recording a long script. Build the narrated preview and watch one complete example at ordinary playback speed. Fix the script, timing or animation directly and continue.
4. Render the final MP4. Check the spoken calculation against the screen, inspect every chapter transition and toggle the captions. Play the exported file and check its duration and audio stream. Link the actual MP4 directly and give its local path. Provide the editable source with the approved audio so the film can be rebuilt without generating the voice again.
