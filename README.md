# Glitcher

A reworking of several scripts found on the web, by Gabriele Franchino and Paolo Cante.

A desktop tool for **glitch / databending** effects on images, built around a
**composable effect pipeline**. Stack effects, tweak parameters with live
preview, save your recipe as a preset, and batch-export it across many files.

Built with [PySide6](https://doc.qt.io/qtforpython/) (Qt), NumPy and Pillow.

## Download — v0.85

Nothing to install, no account needed: download one file and open it.

| Computer | Download |
|---|---|
| **Windows** | [Glitcher.exe](https://github.com/FRNAKK/glitcher/raw/main/Glitcher.exe) — a single file, double-click to open |
| **Mac** (all models: Apple silicon and Intel) | [Glitcher-Mac.dmg](https://github.com/FRNAKK/glitcher/raw/main/Glitcher-Mac.dmg) — one universal `.dmg` |

On launch a short animation plays (the screen "breaks"), and the first time a **guided
tutorial** walks you through the panels and tools. You can replay it any time from
**Help ▸ Show Tutorial**.

### Windows

1. Download `Glitcher.exe` and double-click it. No Python or anything else to install:
   everything is inside the file.
2. First launch: if "Windows protected your PC" appears, click *More info* ▸ *Run anyway*.
   After that it opens normally.

### Mac

The app is not signed by Apple, so the first time it has to be unblocked by hand (this is
expected):

1. Open `Glitcher-Mac.dmg` and drag Glitcher onto the **Applications** folder (follow the arrow).
2. Double-click Glitcher; when the warning appears, click *Done*.
3. System Settings ▸ **Privacy & Security** ▸ at the bottom, click **Open Anyway**.
4. If it says the app "is damaged" instead: open Terminal, paste
   `xattr -cr /Applications/Glitcher.app`, then open it again.
5. Glitcher asks for **Screen Recording** permission: it is only used for the startup
   animation, nothing is saved or sent. Click *Open System Settings*, enable Glitcher, then
   *Quit & Reopen*: the app **restarts by itself** with the full animation. If you decline it
   still works, and the animation starts from a dark screen.

The same steps are drawn inside the `.dmg` window. The links above work for anyone, no
GitHub account required: just send them to whoever wants to try it.

## For developers: run from source

Glitcher is also a **pure-Python package**: the same code runs on macOS, Windows and
Linux. Requires **Python 3.10+**; `pip` pulls in PySide6, NumPy and Pillow.

```bash
git clone https://github.com/FRNAKK/glitcher.git
cd glitcher
python3 -m venv .venv
source .venv/bin/activate                 # Windows: .venv\Scripts\activate
pip install -e .
glitcher                                  # or: python -m glitcher
```

## Using the GUI

1. **Open Image…** opens a fresh document (one layer). Drag & drop, or
   **File ▸ Add Layer(s)…**, adds one or more images as new layers on top of
   whatever's already open instead.
2. Select a layer in the **Layers** panel, then **+ Add effect** to append a
   step to *that layer's* pipeline. Each step shows its own parameters. The
   menu is grouped by category, shows a small live-preview icon per effect,
   and keeps a **Recent** section at the top for whichever you used last.
3. Reorder steps by **dragging** them; toggle one on/off with its **checkbox**.
4. Edit parameters — the preview updates live (debounced, downscaled for speed).
5. **Export Image…** renders the whole composited document at full resolution;
   **Save Project** (`Ctrl+S`) keeps the layered document to keep working on.

### Mix & mask (per step)

Every step has a collapsible **Mix & Mask** section under its parameters, so an
effect doesn't have to hit the whole layer at full strength:

- **Mix** — blends the effect back over its own input (1.0 = full effect,
  0.5 = half strength), the wet/dry knob an audio plugin would give you.
- **Mask** — restricts it to a **rect**, a **radial** circle, or a **linear**
  gradient, positioned with *Center X/Y*, *Size*, *Feather* and *Angle*, and
  flippable with *Invert* (glitch everything *except* the region).

All geometry is a fraction of the image (never pixels), so a mask set up on the
preview means the same thing at full export resolution. A step left on the
defaults (mix 1.0, mask "none") takes a zero-cost fast path.

### Layers

Each layer has its own effect pipeline — glitch layers independently, the way
you'd stack them in Photoshop, instead of one recipe applied to a flattened
image.

- **Layers panel** (top of the sidebar): select a layer (drives what
  Steps/Parameters edit), toggle visibility, reorder with ▲/▼, remove, and
  set opacity/blend mode/scale/rotation. Double-click a layer to rename it.
- **Move tool**: the **Move** button in the zoom bar switches the canvas from
  panning to dragging the layer under the cursor; hold **Space** to pan
  temporarily while it's active.
- **Blend modes**: normal, multiply, screen, add, subtract, difference,
  darken, lighten — alpha-correct compositing (W3C source-over formula), not
  a flat overlay.
- **File ▸ Save/Open Project…** (`.glitchproj`) persists the whole
  document — layers, positions, blend/opacity, and every per-layer
  pipeline — referencing each layer's source image by path rather than
  embedding pixels.
- **Image ▸ Canvas Size…** resizes the canvas explicitly; **Image ▸ Fit
  Canvas to Layers** shrinks/grows it to the union of every layer's bounds
  and re-anchors layers to it (a layer outside the canvas is clipped on
  export, not deleted — resize or drag it back to bring it into view).
- **Layer menu**: **Duplicate Layer** (`Ctrl+J`), **Flip Layer
  Horizontally/Vertically**, **Merge Down** (`Ctrl+E`) and **Flatten Image**.
  Merge/flatten bake the layers below into one — their effect pipelines are
  applied at full resolution and become plain pixels (undo still works; the
  canvas crops what falls outside it, so *Fit Canvas to Layers* first if a
  layer sticks out).
- Closing the app, opening a new image, or opening another project all check
  for unsaved changes first and offer to save the current document.

### Presets

- **File ▸ Save Preset…** writes the pipeline (effects, parameters, enabled
  flags) to a JSON file.
- **File ▸ Load Preset…** restores it. Presets are forward-compatible: unknown
  parameters are dropped and missing ones fall back to defaults.
- **File ▸ Export Recipe as Text…** writes a human-readable summary of the
  current pipeline (one line per effect + its parameters) to a `.txt` file —
  for sharing a recipe in a chat message, distinct from the JSON preset above
  (which is for reloading it, not reading it).

### Export options

**File ▸ Export Image…** and **File ▸ Batch Export…** both open an export
options dialog before writing anything: JPEG/WebP quality, an optional resize
cap (downscale the longest side before saving), and — Export Image… only, if
the document has more than one layer — "also export each layer separately"
(writes one extra file per layer, named `<name>_layer<N>_<layer name>.<ext>`,
alongside the main composite). Batch Export's dialog also picks the output
format and filename suffix (previously fixed to PNG / `_glitched`).

### Animation

**File ▸ Export Animation…** renders the document as a looping animation —
**animated GIF**, **animated WebP**, or a numbered **PNG frame sequence** (the
honest answer for "video": the frames drop straight into whatever video tool
you already use, no ffmpeg dependency here). Two ways to make it move:

- **Reseed effects each frame** — steps every effect's *Seed* one notch per
  frame, so the noise redraws itself (the boiling, flickering glitch loop).
  Only effects that *have* a seed move; the dialog says so if none do.
- **Sweep a parameter** — walks one parameter of one step from a start value
  to an end value across the frames, with **ping-pong** to come back to the
  start for a seamless loop.

Frames render at the size you pick (default 720px longest side), not at full
resolution — an animation is many images, and this matches what the preview
showed while you set it up.

### Batch export

**File ▸ Batch Export…** applies the current pipeline at full resolution to
many images at once and writes into a folder you choose (format/suffix/quality
chosen via the export options dialog above). Files that fail are reported
individually; the rest still complete.

### Undo / redo

`Ctrl+Z` / `Ctrl+Shift+Z` (and the **Edit** menu) walk a 50-step history of the
pipeline state.

### Keyboard shortcuts (Photoshop-compatible)

The default keymap follows Photoshop (`Ctrl` is ⌘ on macOS), so the muscle
memory carries over: `V` Move, `H` Hand, `B` Brush, `E` Eraser, `G` Fill,
`I` Eyedropper, `T` Type, `D` default colors, `X` swap, `[ ]` size,
`Shift+[ ]` hardness, `1`…`0` opacity (of the paint tool, or of the selected
layer when none is active), `Alt`+click to sample a color, hold `Space` to pan,
`Tab` to hide every panel (while the canvas has focus), `F` fullscreen.
Layers: `Ctrl+Shift+N` new, `Ctrl+J` duplicate, `Ctrl+E` merge down,
`Ctrl+Shift+E` flatten, `Ctrl+]`/`Ctrl+[` and `Ctrl+Shift+]`/`[` to restack,
`Alt+]`/`Alt+[` to select above/below. Image: `Ctrl+L` Levels, `Ctrl+U`
Hue/Saturation, `Ctrl+Shift+U` Desaturate, `Ctrl+I` Invert, `Ctrl+Alt+C`
Canvas Size — each adjustment lands as a regular, editable pipeline step.
`Ctrl+S` saves the project, `Ctrl+Shift+S` saves it as, `Ctrl+Alt+Shift+W`
exports the image.

**View ▸ Keyboard Shortcuts ▸ Image Glitcher (classic)** switches back to the
original scheme, where `Ctrl+S` exports the image. **Help ▸ Keyboard
Shortcuts** lists every binding of the active scheme.

## Headless CLI

Same presets as the GUI. These commands do **not** open a window:

```bash
glitcher apply preset.json input.png output.png
glitcher batch preset.json in1.png in2.jpg -o ./out
glitcher render project.glitchproj output.png
glitcher animate project.glitchproj loop.gif --frames 24 --fps 12
glitcher animate photo.png sweep.webp --preset preset.json \
    --param "2:threshold" --from 0 --to 255 --pingpong
```

More commands (`glitcher --help`, `glitcher <command> --help`):

```bash
glitcher list-effects [--json] [--category "Color & Tone"]   # what exists
glitcher describe pixel_sort                                 # params, ranges, defaults, help, intensity
glitcher generate in.png out.png --mood subtle_vhs --seed 7 [--save-preset gen.json]
glitcher variations in.png ./vars --preset preset.json --count 8   # reseeded: in_var01.png ...
glitcher batch preset.json ./photos -o ./out --recursive --quality 85 --max-side 2048
```

`apply`, `batch`, `generate` and `variations` accept `--quality` (JPEG/WebP, 1-100),
`--max-side` and `--overwrite`. **Existing files are never replaced by default**: a taken
name becomes `name_1.png`, `name_2.png`... (the real path is printed); pass `--overwrite`
to replace. `batch` expands folder arguments to their images (`--recursive` for
sub-folders). Exit codes: 0 ok, 1 runtime errors (bad preset, a failed file in a batch), 2
invalid arguments; errors go to stderr without a traceback.

`render` composites a whole layered `.glitchproj` project (every layer's own
pipeline, blend mode, position) at full resolution — the headless equivalent
of File ▸ Export Image… (without the export-options dialog: always full
resolution, PNG-or-whatever-`output.png`'s-extension-implies, single file).

`animate` mirrors **File ▸ Export Animation…**: a `.glitchproj` carries its own
effects, a plain image needs `--preset`. Without `--param` it reseeds every
effect frame by frame; `--param "<step>:<name>"` (1-based step index, as shown
in the Steps list) sweeps one parameter between `--from` and `--to`. The output
extension picks the format (`.gif`, `.webp`, or a numbered PNG sequence).

`glitcher` / `glitcher gui` still launch the desktop app.

## Effects

47 effects, each a self-registering module under `glitcher/effects/`, grouped into
6 categories (the same grouping the "+ Add effect" menu uses). Randomised effects
take a **seed** so results are reproducible. Effects marked ★ were ported from
Tomasz Sulej's [`generateme`](https://github.com/tsulej/generateme) (Unlicense —
public domain); each reimplements the described technique in vectorized numpy
rather than translating the original Processing/Java line-by-line.

### Pixel Displacement

- **Acid Shift** ★ — rolls each scanline horizontally by a different, jagged random amount from a lookup table, for a harsh VJ-style scanline tear (unsmoothed, unlike Pixel Drift).
- **Block Echo** — stamps copies of small rectangular blocks at randomly offset positions, echoing chunks of the image over themselves.
- **Grain Resynth** ★ — splits the image into a grid of grains and replaces a fraction with the closest-matching (by average color) grain from a handful of random candidates elsewhere — a self-similarity reshuffle.
- **Image Lens** ★ — uses one of the image's own color channels as a height field to push pixels radially outward from the center, like a content-driven lens distortion or heat haze.
- **Liquid Melt** ★ — feedback melt: each iteration resamples every pixel from a position offset by its own current red-channel value, then blends into the next frame, producing a flowing liquid-like distortion.
- **Pixel Drift** — drifts each row or column horizontally by a smoothed random amount, like a signal losing sync.
- **Pixel Sort** — sorts runs of pixels that pass a brightness threshold, ported from Kim Asendorf's `ASDFPixelSort`. `direction` sorts along rows, columns, both, or an arbitrary diagonal `angle` (rotates, sorts, rotates back).
- **Screen Decay** ★ — repeatedly copies a small random region and pastes it back shifted slightly downward, accumulating into a melting/decaying screen-burn look.
- **Slice Shift** — displaces random horizontal or vertical slabs of the image, a classic data-corruption look.
- **Wave Distort** — sinusoidal displacement per row or column, with optional per-line jitter for a less regular wave.

### Corruption & Compression

- **Bit XOR** — databend-style XOR of pixel bytes against a constant value, the classic bit-flip glitch.
- **Byte Shuffle** ★ — splits the flattened RGB byte stream into fixed-size chunks and shuffles a fraction of them; operating on the flat stream (not 2D blocks) makes the glitches cut diagonally across scanlines, unlike Block Echo or Mosaic.
- **Byte Echo** — treats the RGB byte stream as audio and adds delayed, decaying echoes (the databending "delay pedal"); `blend` gives slanted ghosts, `wrap` adds bytes with overflow for harsh colour noise. Seeded delay jitter.
- **Chroma Subsample** — keeps luma sharp but averages colour over big blocks (4:2:0, 4:1:1, 4:4:0) with an optional per-row colour slide, so colour bleeds out of the lines like bad video. Block size is a fraction of the width.
- **Corrupted Tiles** — replaces random rectangular tiles with a single glitched color, like corrupted compression macroblocks.
- **Datamosh Smear** — smears bands of the image in one direction, mimicking dropped video keyframes.
- **JPEG Decay** — repeatedly round-trips the image through low-quality JPEG compression to accumulate compression artifacts.
- **LZ Corrupt** ★ — simulates a corrupted LZ77 back-reference: repeatedly copies a span of bytes from a random earlier position onto another, as if a compressed stream's offset/length pair had been scrambled.
- **PNG Glitch** ★ — simulates real PNG scanline-filter corruption: each row is delta-encoded against the pixel to its left (the PNG "Sub" predictor), a few deltas are corrupted, then the row is reconstructed — the corruption cascades as a color-bleed streak across the rest of the row.
- **Wavelet Smear** ★ — a vectorized Haar wavelet transform per row: detail coefficients below a threshold are zeroed before the inverse transform, smearing the image into blocky multi-scale bands (distinct from JPEG Decay's DCT-based artifacts).

### Color & Tone

- **Channel Swap** — permutes the R/G/B planes into a different channel order, blendable via `mix`.
- **Color Quantize** — reduces the bit depth of each color channel, a posterized/banded look.
- **Gradient Map** — remaps brightness onto a duotone/tritone palette (eight presets), with a mix and an invert switch.
- **Dither** — ordered (Bayer 4×4) dithering, reduces color levels with a spatial dot pattern instead of flat banding.
- **Hue / Saturation** — rotates every hue around the color wheel and scales saturation and brightness.
- **Levels** — black point / white point / gamma tonal remap, all channels or one, via a 256-entry lookup table.
- **Sharpen / Blur** — gaussian blur or unsharp mask, for finishing a piece (or softening one layer under a harsher one).
- **Fractalize** ★ — treats each pixel's red/green as a point on the complex plane and iterates it through the Mandelbrot escape-time formula, recoloring by how fast it escaped and blending the result back over the original.
- **Solarize** — inverts pixel values above a brightness threshold, a classic darkroom solarization effect.

### Analog & Broadcast

- **Chromatic Echo** — stacks faded, offset copies of the image on top of itself for a ghosting/echo trail.
- **CRT Vignette** — darkens the corners with a soft radial falloff, like an old CRT screen.
- **Film Grain** — random per-pixel noise overlaid onto the image, like film grain or sensor noise.
- **Glow** — bright areas bleed soft light onto their surroundings, an overexposed bloom filter.
- **Interlace** — shifts even and odd scanlines in opposite directions (combing) and drops the odd field in random bands, doubling lines like a broken interlaced capture.
- **RGB Shift** — chromatic aberration, offsets the red, green and blue channels independently.
- **Scanlines** — CRT-style periodic dark lines, horizontal or vertical, with an optional phosphor tint.
- **VHS Tape** ★ — splits the image into luma and chroma, blurs only the chroma horizontally (NTSC's much lower color bandwidth) and adds per-row sync jitter plus chroma noise — a well-worn analog tape look.

### Geometric & Optical

- **Kaleidoscope** — mirrors one quarter of the image across both axes for a 4-fold symmetric pattern.
- **Mosaic** — downscales into blocky cells and scales back up, classic low-res pixelation.
- **Octave Warp** ★ — warps the image with several stacked octaves of sine displacement at different frequencies/phases, each weaker than the last, wrapping toroidally for an organic, layered ripple (the source sketch was misleadingly named "slitscan" — it isn't slit-scan, so this app names it for what it does).
- **Rotate** — rotates the whole image around its center, cropped back to the original canvas with transparent corners.
- **Seam Slice** ★ — cuts the image into bands at the rows with the least brightness change (natural, low-detail seams, not a fixed grid) and shifts each band horizontally — a content-aware alternative to Slice Shift's uniform slabs.

### Generative & Painterly

- **Decompose Paint** — splits each color plane into a quadtree of blocks (finer over detailed edges, coarser over flat areas) and repaints every block with a single flat style (solid color, sorted pixels, lightest/darkest, or stripes). Ported from `old/decompose_paint_w_notes.pde`; applies the same style to every channel plane instead of randomizing per channel/click, and uses a simpler mean-deviation edge score instead of the original's histogram statistic.
- **Halftone** — redraws the image as CMYK dots on rotated screens over white paper; cell size is a fraction of the width.
- **Neon Edges** — Sobel outlines with glow, in a fixed neon, rainbow-by-direction or source colour, over a darkened copy.
- **FM** — phase-modulates each row's channel values onto a cosine carrier, then demodulates and low-pass filters the result. Ported from `old/fm_1.pde`; carrier/bandwidth are plain parameters instead of mouse position, and it always processes plain RGB (the sketch's own default).
- **Pix2Line** — traces each row into flat-colored line segments, starting a new segment wherever the chosen channel (brightness/hue/saturation/R/G/B) jumps past a tolerance since the segment's start pixel. Ported from Tomasz Sulej's [`pix2line`](https://github.com/tsulej/generateme/tree/master/pix2line) (GenerateMe); drops the original's Perlin-noise grid snapping, which only jittered the segment edges cosmetically.

Four of the ★ effects above (Grain Resynth, LZ Corrupt, Seam Slice, VHS Tape) are
deliberately loose reinterpretations, not ports: their `generateme` originals
(`granularresynth`, `lz77_images`, `imageslicer`, `ntsc_analogtv`/
`composite_video_simulator`) rely on either a sequential algorithm that doesn't
vectorize in numpy (a real LZ77 compressor, Felzenszwalb graph segmentation,
brute-force grain search) or source code that isn't actually in the repository
(`ntsc_analogtv`'s signal processing lives in a compiled `.jar`). Each keeps the
*visual signature* of the original technique in a form that's a single batch of
vectorized array operations. One candidate, `imsyntex` (patch-based texture
synthesis), was left out entirely — even its own author's comment calls it "slow
as hell" in native Processing, since each pixel causally depends on already-
synthesized neighbors; no numpy trick removes that.

Every effect also declares a `description` and per-parameter `help` text, shown
live in the GUI's parameter panel (enforced by
`tests/test_effects.py::test_effect_and_params_are_documented`); every effect
also declares one of the 6 categories above (enforced by
`tests/test_effects.py::test_effect_has_a_known_category`).

## Development

```bash
pip install -e ".[dev]"
pytest
```

### Architecture

```
glitcher/        # pure core, no Qt — fully unit-tested
  cli.py         # argparse: gui (default) / apply / batch / render / animate
  animate.py     # one document -> one document per frame (reseed / param sweep)
  canvas.py      # Layer/Document, blend modes, compositing, layer commands
  mask.py        # per-step wet/dry mix + rect/radial/linear masks
  base.py        # BaseEffect + typed Param dataclasses (Int/Float/Enum/Bool)
  registry.py    # name -> effect-class registry (@register_effect)
  pipeline.py    # ordered, enable-able list of steps applied left-to-right
  serialize.py   # pipeline <-> JSON preset (validated, forgiving on params)
  effects/       # one self-registering module per effect

ui/              # PySide6 GUI
  app.py         # QApplication entry point
  main_window.py # preview + pipeline editor + presets/undo/batch/drag&drop
  param_widgets.py  # auto-builds widgets from an effect's Param tuple
  history.py     # bounded undo/redo stack of pipeline snapshots
  batch.py       # pipeline -> many files (no Qt; unit-tested)
  animate_dialog.py # frames/fps/mode picker for Export Animation…
  image_io.py    # load/save as (H, W, 4) RGBA uint8, incl. GIF/WebP animation
  preview.py     # numpy RGBA -> scaled QPixmap

old/             # original Processing (.pde) sketches kept as reference
```

**Adding an effect:** create `glitcher/effects/my_effect.py` with a
`BaseEffect` subclass decorated `@register_effect`, declare its `params`, and
implement `apply(img, values)` returning a **new** array (never mutate the
input). Add it to `glitcher/effects/__init__.py`. The GUI picks it up
automatically and builds its parameter widgets.
