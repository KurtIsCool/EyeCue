# EyeCue — Manual 2D Eye Animation (Offline Desktop MVP, v0.2)

EyeCue is a standalone, offline desktop app for manually animating **user-supplied transparent PNG eye assets** in 2D video work. It is designed around a fast manual workflow: move to a frame, press an eye action, enter timing, then fine-tune the resulting editable keyframes on a frame-based timeline.

EyeCue does **not** use AI, generate faces, redraw character art, replace faces, infer gaze from dialogue, require a cloud account, or require a plug-in for another editor. It links the assets you provide and only composites, masks, transforms, and keys them.

## Included MVP functionality

- Create projects at custom sizes, including 1080p, 1440p and 4K presets, at 12/15/24/25/30/60 FPS.
- Import PNG eye layers individually and classify them as eye whites, irises, pupils, upper/lower lids, brows, highlights, tears, full eye expressions, face reference, or overlays.
- Keep linked asset paths in the project instead of copying the source art.
- Position each asset; set anchors, layer order, opacity and visibility.
- Configure and visually draw an elliptical safe pupil mask for each eye; pupil and iris alpha is clipped to the configured mask.
- Set maximum pupil movement ranges for each eye.
- Use clear **gaze, blink, and expression** action buttons.
- Every action opens timing controls for start time, transition-in, hold, transition-out, easing, intensity, eye selection, repeat, loop, return-to-neutral, and replace-versus-add behavior.
- Generate editable, frame-based keys for gaze, lids, brows, pupil scale, highlights, tears, blink and expression controls.
- Move keyframes directly in the timeline; Shift-select multiple keys; copy, paste, duplicate and delete selected keys; edit keyframe frame/value/easing in the inspector; lock, hide and rename tracks.
- Preview with checkerboard transparency, zoom/pan, guides, eye masks, movement boundaries, anchors, onion skinning, and selectable preview FPS.
- Add manual beat markers and link optional audio/video reference paths (no automatic gaze claims).
- Save/reopen `.eyecue.json` project files with atomic writes; autosave recovery copies are created while unsaved work is open.
- Export transparent PNG sequences, separate layer PNG sequences, JSON cue sheets, CSV cue sheets, and transparent WebM or ProRes 4444 MOV through a local FFmpeg installation.


## v0.2 workflow and reliability improvements

- **Correct playhead placement:** the action dialog now reliably uses the current playhead when “Start at current playhead” is selected.
- **Reusable action presets:** save the most recently created gaze, blink, or expression action—including its timing, easing, intensity, eye selection, repeat, loop, return, and blend/replace choices—and re-open it for review at a new playhead. Pose snapshots remain available for storing the current rig state.
- **Faster timeline editing:** Shift-click to select multiple keyframes. Use **Copy**, **Paste**, **Duplicate**, or **Delete** from the timeline bar, Edit menu, or the timeline keyboard shortcuts. Pasted keys land relative to the current playhead.
- **Deterministic keyframes:** moving or editing a key onto an occupied frame replaces the old key at that frame rather than retaining ambiguous duplicate values.
- **Expression layer fix:** global `Eye highlights` and `Tears` asset roles now correctly respond to highlight and tear tracks. Brow rotation keeps the configured anchor stable rather than visibly jumping when the image expands.
- **Safer projects:** normal project saves write to a temporary file before replacing the project file, reducing risk from interrupted writes.

Timeline shortcuts work while the timeline has focus: `Ctrl/Cmd+C` copies selected keys, `Ctrl/Cmd+V` pastes at the playhead, `Delete` removes selected keys, and the left/right arrow keys step frames. Space toggles playback when text-entry controls are not focused.

## What the current MVP intentionally keeps simple

- Audio reference is linked for manual timing/marker work; it does not yet draw an audio waveform or provide playback controls.
- The safe pupil area is an editable ellipse in this build. Polygon/freehand masks and dedicated per-layer alpha masks are a planned extension.
- The app includes a full set of expression action controls, but exact visual results depend on which compatible eyelid, eyebrow, highlight, and tear PNG layers you supply.
- In the absence of eyelid PNGs, blink fallback fades pupil/iris visibility inside the safe eye area rather than inventing/redrawing eyelids.
- Full eye-expression PNGs are imported and layered as assets; automated expression-swap selection is reserved for a later preset-mapping pass.

## Run locally

EyeCue uses Python's built-in Tk desktop toolkit plus Pillow.

```bash
python -m pip install -r requirements.txt
python app.py
```

macOS/Linux helper:

```bash
./run_eyecue.sh
```

The app works offline after Pillow is installed. Transparent alpha-video export additionally requires a local `ffmpeg` executable available on your system PATH.

## Package as a native application

The included scripts package the app using PyInstaller locally:

- Windows: `build_windows.bat`
- macOS/Linux: `./build_macos_linux.sh`

They create the app under `dist/EyeCue`. Packaging is local and does not add cloud services or plug-ins.

## Basic workflow

1. Open **New Project** and choose canvas size and FPS.
2. On **Asset Setup**, import your transparent PNG layers and assign roles.
3. Position layers, set layer order/anchors, then define each eye's safe movement ellipse and pupil range.
4. Move to **Animate** and place the playhead.
5. Press an action such as **Look Left**, **Blink**, or **Happy**.
6. Enter timing and intensity, then choose whether to blend or replace in the selected range.
7. Drag or edit the generated keys on the timeline.
8. Export a transparent PNG sequence, cue data, separate layers, or alpha video.

## JSON cue format

The JSON export is one readable cue object per output frame. The main values are normalized where practical:

- `pupil_x`, `pupil_y`: `-1.0` to `1.0`
- `blink`, `upper_lid`, `lower_lid`: `0.0` to `1.0`
- `pupil_scale`: constrained to `0.5` to `1.5`
- Brow movement and rotation are relative rig controls

Example:

```json
{
  "time": 0.0,
  "frame": 0,
  "left_eye": {
    "pupil_x": 0.0,
    "pupil_y": 0.0,
    "pupil_scale": 1.0,
    "upper_lid": 0.0,
    "lower_lid": 0.0,
    "blink": 0.0,
    "brow_x": 0.0,
    "brow_y": 0.0,
    "brow_rotation": 0.0
  },
  "right_eye": { "...": "same fields" },
  "expression": "neutral",
  "gaze": "center",
  "event": "none"
}
```

## Source layout

- `app.py` — complete desktop application and renderer.
- `requirements.txt` — Pillow only.
- `run_eyecue.sh` — macOS/Linux launcher.
- `build_windows.bat`, `build_macos_linux.sh` — optional local native-packaging helpers.

## Smoke test

A non-GUI model smoke test is included:

```bash
python app.py --smoke-test
```

On Linux systems with `xvfb-run`, the desktop integration test validates the actual Tk UI, action generation, renderer, timing dialog, clipboard timeline editing, and project serialization:

```bash
xvfb-run -a python tests/gui_integration_test.py
```
