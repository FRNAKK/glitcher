"""Command-line entry: GUI by default, headless apply/batch from a preset.

``glitcher`` with no arguments opens the desktop app. ``apply`` and ``batch``
stay Qt-free so they work over SSH or in scripts.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path

import glitcher.effects  # noqa: F401 — register effects
from glitcher.animate import MAX_FRAMES, AnimationSpec, frame_documents, has_animatable_seed, parse_track
from glitcher.base import EFFECT_CATEGORIES, EnumParam, FloatParam, IntParam
from glitcher.canvas import Document, Layer, render_document
from glitcher.custom_effects import register_all_custom_effects
from glitcher.mood import MOODS, format_recipe, generate_pipeline, parse_intensity
from glitcher.registry import all_effects, get_effect, is_registered
from glitcher.serialize import load_pipeline, save_pipeline
from glitcher.user_moods import all_moods
from ui.batch import claim_output_path, export_batch, reserve_output_path, validate_output_args
from ui.image_io import IMAGE_EXTENSIONS, downscale_for_preview, load_image, save_animation, save_image
from ui.project_io import load_project


LOSSY_EXTENSIONS = {".jpg", ".jpeg", ".webp"}  # the only formats --quality affects


class UsageError(ValueError):
    """Invalid command-line arguments (exit code 2)."""


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="glitcher",
        description="Image glitch / databending tool.",
    )
    sub = parser.add_subparsers(dest="command")

    sub.add_parser("gui", help="open the desktop app (default)")

    apply_p = sub.add_parser("apply", help="apply a JSON preset to one image")
    apply_p.add_argument("preset", type=Path, help="pipeline preset (.json)")
    apply_p.add_argument("source", type=Path, help="input image")
    apply_p.add_argument("dest", type=Path, help="output image")
    _add_output_flags(apply_p)

    batch_p = sub.add_parser("batch", help="apply a JSON preset to many images")
    batch_p.add_argument("preset", type=Path, help="pipeline preset (.json)")
    batch_p.add_argument("sources", nargs="+", type=Path, help="input images and/or folders")
    batch_p.add_argument("-o", "--output-dir", type=Path, required=True, help="folder for glitched files")
    batch_p.add_argument("--suffix", default="_glitched")
    batch_p.add_argument("--ext", default=".png", help="output extension (default: .png)")
    batch_p.add_argument("--recursive", action="store_true", help="descend into folder arguments")
    _add_output_flags(batch_p)

    list_p = sub.add_parser("list-effects", help="list the available effects")
    list_p.add_argument("--json", action="store_true", help="machine-readable output")
    list_p.add_argument("--category", help="only this category (e.g. 'Color & Tone')")

    describe_p = sub.add_parser("describe", help="show an effect's parameters, ranges and help")
    describe_p.add_argument("effect", help="effect name (see list-effects)")

    gen_p = sub.add_parser("generate", help="glitch an image with a random pipeline from a mood + seed")
    gen_p.add_argument("source", type=Path, help="input image")
    gen_p.add_argument("dest", type=Path, help="output image")
    gen_p.add_argument("--mood", required=True, help=f"one of: {', '.join(MOODS)}, or a saved user mood (user_<id>)")
    gen_p.add_argument("--seed", type=int, help="reproducible seed (random, and printed, if omitted)")
    gen_p.add_argument("--save-preset", type=Path, help="also write the generated pipeline as a preset")
    gen_p.add_argument("--intensity", metavar="LO-HI",
                       help="override the mood's intensity range, e.g. 0.2-0.6 (each 0..1)")
    _add_output_flags(gen_p)

    var_p = sub.add_parser("variations", help="render N reseeded variations of an image with a preset")
    var_p.add_argument("source", type=Path, help="input image")
    var_p.add_argument("outdir", type=Path, help="folder for the variations")
    var_p.add_argument("--preset", type=Path, required=True, help="pipeline preset (.json)")
    var_p.add_argument("--count", type=int, default=4, help="how many variations (default: 4)")
    _add_output_flags(var_p)

    animate_p = sub.add_parser(
        "animate",
        help="render an animated GIF/WebP (or PNG sequence) from a project or image + preset",
    )
    animate_p.add_argument("source", type=Path, help="project (.glitchproj) or image")
    animate_p.add_argument("dest", type=Path, help="output .gif / .webp / .png sequence")
    animate_p.add_argument("--preset", type=Path, help="pipeline preset (required for an image source)")
    animate_p.add_argument("--frames", type=int, default=24)
    animate_p.add_argument("--fps", type=int, default=12)
    animate_p.add_argument("--max-side", type=int, default=720, help="longest side of each frame")
    animate_p.add_argument("--param", help="'<step index>:<param>' to sweep instead of reseeding")
    animate_p.add_argument("--from", dest="start", type=float, default=None)
    animate_p.add_argument("--to", dest="end", type=float, default=None)
    animate_p.add_argument("--pingpong", action="store_true", help="play back to the start")
    animate_p.add_argument(
        "--track", action="append", default=[], metavar="STEP:PARAM:WAVE[:FROM:TO[:CYCLES[:SEED]]]",
        help="modulate a parameter (repeatable); WAVE is linear, sine, triangle, saw, noise or random",
    )
    animate_p.add_argument(
        "--reseed", action="store_true", help="with --track: also redraw every Seed each frame"
    )

    render_p = sub.add_parser(
        "render",
        help="render a layered project (.glitchproj) to a single image",
    )
    render_p.add_argument("project", type=Path, help="project file (.glitchproj)")
    render_p.add_argument("dest", type=Path, help="output image")

    return parser


def _add_output_flags(p: argparse.ArgumentParser) -> None:
    p.add_argument("--quality", type=int, help="JPEG/WebP quality, 1-100")
    p.add_argument("--max-side", type=int, help="downscale so the longest side is at most this")
    p.add_argument("--overwrite", action="store_true", help="replace existing files (default: add _1, _2...)")


def _check_output_flags(args) -> None:
    if args.quality is not None and not 1 <= args.quality <= 100:
        raise UsageError(f"--quality must be between 1 and 100, got {args.quality}")
    if args.max_side is not None and args.max_side < 1:
        raise UsageError(f"--max-side must be at least 1, got {args.max_side}")


def _warn_quality_ignored(args, extension: str) -> None:
    if args.quality is not None and extension.lower() not in LOSSY_EXTENSIONS:
        print(
            f"warning: --quality has no effect on {extension.lower() or 'this'} output "
            "(only .jpg/.jpeg/.webp)",
            file=sys.stderr,
        )


def _save(rendered, dest: Path, args, source: Path | None = None, claimed: set | None = None) -> Path:
    """Write ``rendered`` honouring --max-side/--quality/--overwrite; return the real path.

    Never overwrites the source image, nor a file already written in this run."""
    if args.max_side:
        rendered = downscale_for_preview(rendered, args.max_side)
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        dest, reserved = claim_output_path(dest, source=source, overwrite=args.overwrite, claimed=claimed)
    except ValueError as exc:
        raise UsageError(str(exc)) from exc
    try:
        save_image(rendered, dest, quality=args.quality)
    except Exception:
        if reserved:
            dest.unlink(missing_ok=True)
        raise
    return dest


def _require_file(path: Path) -> None:
    if not path.is_file():
        raise UsageError(f"no such file: {path}")


def _cmd_apply(args) -> int:
    _check_output_flags(args)
    _require_file(args.source)
    _require_file(args.preset)
    _warn_quality_ignored(args, args.dest.suffix)
    pipeline = load_pipeline(args.preset)
    print(_save(pipeline.apply(load_image(args.source)), args.dest, args, source=args.source))
    return 0


def collect_sources(paths: list[Path], recursive: bool) -> list[Path]:
    """Files as given; folders expanded to their images (top level, or all levels)."""
    found: list[Path] = []
    for path in paths:
        if path.is_dir():
            walk = path.rglob("*") if recursive else path.glob("*")
            found.extend(sorted(p for p in walk if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS))
        elif path.is_file():
            found.append(path)
        else:
            raise UsageError(f"no such file or folder: {path}")
    if not found:
        raise UsageError("no images found in the given folder(s)")
    return found


def _cmd_batch(args) -> int:
    _check_output_flags(args)
    try:
        validate_output_args(args.suffix, args.ext, args.quality, args.max_side)
    except ValueError as exc:
        raise UsageError(str(exc)) from exc
    _require_file(args.preset)
    _warn_quality_ignored(args, args.ext if args.ext.startswith(".") else "." + args.ext)
    sources = collect_sources(args.sources, args.recursive)
    pipeline = load_pipeline(args.preset)
    result = export_batch(
        pipeline,
        sources,
        args.output_dir,
        suffix=args.suffix,
        extension=args.ext,
        quality=args.quality,
        resize_max_side=args.max_side,
        overwrite=args.overwrite,
        progress=lambda i, total, name: print(f"{i + 1}/{total} {name}", file=sys.stderr),
    )
    for path in result.succeeded:
        print(path)
    for path, err in result.failed:
        print(f"FAILED {path}: {err}", file=sys.stderr)
    return 1 if result.failed else 0


def _cmd_list_effects(args) -> int:
    effects = all_effects()
    if args.category:
        wanted = args.category.strip().lower()
        effects = [e for e in effects if e.category.lower() == wanted]
        if not effects:
            raise UsageError(f"no effects in category {args.category!r}; categories: {', '.join(EFFECT_CATEGORIES)}")
    if args.json:
        rows = [{"name": e.name, "label": e.label, "category": e.category, "description": e.description} for e in effects]
        print(json.dumps(rows, indent=2))
        return 0
    for category in EFFECT_CATEGORIES:
        group = [e for e in effects if e.category == category]
        if group:
            print(f"{category}:")
            for e in group:
                print(f"  {e.name:<22} {e.label}")
    return 0


def _param_lines(p) -> list[str]:
    if isinstance(p, (IntParam, FloatParam)):
        kind = f"{type(p).__name__[:-5].lower()} {p.min}..{p.max}"
        extra = f", intensity={p.intensity}"
    elif isinstance(p, EnumParam):
        kind, extra = "enum " + "|".join(p.options), ""
    else:
        kind, extra = "bool", ""
    lines = [f"  {p.name} ({kind}, default {p.default}{extra})"]
    if p.help:
        lines.append(f"      {p.help}")
    return lines


def _cmd_describe(args) -> int:
    if not is_registered(args.effect):
        raise UsageError(f"unknown effect {args.effect!r}; try 'glitcher list-effects'")
    e = get_effect(args.effect)
    print(f"{e.name} - {e.label} [{e.category}]")
    print(e.description)
    print("Parameters:")
    for p in e.params:
        print("\n".join(_param_lines(p)))
    return 0


def _cmd_generate(args) -> int:
    _check_output_flags(args)
    _require_file(args.source)
    moods = all_moods()
    if args.mood not in moods:
        raise UsageError(f"unknown mood {args.mood!r}; choose from: {', '.join(moods)}")
    try:
        intensity = parse_intensity(args.intensity) if args.intensity is not None else None
    except ValueError as exc:
        raise UsageError(str(exc)) from exc
    seed = args.seed if args.seed is not None else random.randrange(2**31)
    pipeline = generate_pipeline(args.mood, seed, intensity=intensity, moods=moods)
    print(f"recipe: {format_recipe(args.mood, seed, intensity, moods)}", file=sys.stderr)
    if args.save_preset:
        args.save_preset.parent.mkdir(parents=True, exist_ok=True)
        target = args.save_preset if args.overwrite else reserve_output_path(args.save_preset)
        save_pipeline(pipeline, target)
        print(target, file=sys.stderr)
    _warn_quality_ignored(args, args.dest.suffix)
    print(_save(pipeline.apply(load_image(args.source)), args.dest, args, source=args.source))
    return 0


def _cmd_variations(args) -> int:
    _check_output_flags(args)
    _require_file(args.source)
    if not 1 <= args.count <= MAX_FRAMES:
        raise UsageError(f"--count must be between 1 and {MAX_FRAMES}, got {args.count}")
    _require_file(args.preset)
    document = Document.from_layer(Layer(source=load_image(args.source), pipeline=load_pipeline(args.preset)))
    if not has_animatable_seed(document):
        raise UsageError(
            "this preset has no enabled effect with a 'seed' parameter, so every variation "
            "would be identical; use 'generate' or a preset with a randomised effect"
        )
    _warn_quality_ignored(args, ".png")
    claimed: set = set()
    # Reuse the animation reseeder: frame i is the preset with every seed advanced by i.
    # AnimationSpec needs >= 2 frames, so ask for at least 2 and keep the first `count`.
    docs = frame_documents(document, AnimationSpec(frames=max(2, args.count), mode="reseed"))
    for i, doc in enumerate(docs[: args.count], start=1):
        print(f"{i}/{args.count}", file=sys.stderr)
        dest = args.outdir / f"{args.source.stem}_var{i:02d}.png"
        print(_save(render_document(doc, scale=1.0), dest, args, source=args.source, claimed=claimed))
    return 0


def _warn_about_missing_masks(missing_mask_ids: list[str]) -> None:
    if missing_mask_ids:
        print(
            f"warning: {len(missing_mask_ids)} painted mask(s) have no asset file — "
            "applying no effect there",
            file=sys.stderr,
        )


def _cmd_render(project: Path, dest: Path) -> int:
    _require_file(project)
    document, _, missing_mask_ids = load_project(project)
    _warn_about_missing_masks(missing_mask_ids)
    rendered = render_document(document, scale=1.0)
    dest.parent.mkdir(parents=True, exist_ok=True)
    save_image(rendered, dest)
    print(dest)
    return 0


def _document_from_source(source: Path, preset: Path | None):
    """A project file, or a plain image plus a preset, as one Document."""
    if source.suffix.lower() == ".glitchproj":
        document, _, missing_mask_ids = load_project(source)
        _warn_about_missing_masks(missing_mask_ids)
        return document
    if preset is None:
        raise ValueError("an image source needs --preset (a .glitchproj carries its own effects)")
    return Document.from_layer(Layer(source=load_image(source), pipeline=load_pipeline(preset)))


def _cmd_animate(args) -> int:
    document = _document_from_source(args.source, args.preset)
    if args.track and args.param:
        raise ValueError("use either --param or --track, not both")
    if args.track and (args.start is not None or args.end is not None):
        raise ValueError("--from/--to belong to --param; put FROM:TO inside each --track instead")
    if args.reseed and not args.track:
        raise ValueError("--reseed only combines with --track (without tracks it is the default)")
    if args.track:
        layer_id = document.layers[-1].id if document.layers else None
        pipeline = document.layers[-1].pipeline if document.layers else None
        spec = AnimationSpec(
            frames=args.frames,
            fps=args.fps,
            mode="reseed" if args.reseed else "tracks",
            pingpong=args.pingpong,
            layer_id=layer_id,
            tracks=tuple(parse_track(t, layer_id, pipeline) for t in args.track),
        )
        if args.pingpong and all(t.wave != "linear" for t in spec.tracks):
            raise ValueError("--pingpong only affects linear tracks; periodic waves already loop")
    elif args.param:
        step_text, _, param = args.param.partition(":")
        if not param:
            raise ValueError("--param must look like '<step index>:<param name>', e.g. '1:threshold'")
        spec = AnimationSpec(
            frames=args.frames,
            fps=args.fps,
            mode="param",
            pingpong=args.pingpong,
            layer_id=document.layers[-1].id if document.layers else None,
            step_index=int(step_text) - 1,  # 1-based on the command line, like the GUI's step list
            param=param,
            start=0.0 if args.start is None else args.start,
            end=1.0 if args.end is None else args.end,
        )
    else:
        spec = AnimationSpec(frames=args.frames, fps=args.fps, mode="reseed", pingpong=args.pingpong)

    longest = max(document.width, document.height) or 1
    scale = min(1.0, args.max_side / longest)
    cache: dict = {}
    frames = []
    for i, frame_doc in enumerate(frame_documents(document, spec), start=1):
        print(f"{i}/{spec.frames}", file=sys.stderr)
        frames.append(render_document(frame_doc, scale=scale, layer_cache=cache))
    args.dest.parent.mkdir(parents=True, exist_ok=True)
    written = save_animation(frames, args.dest, fps=spec.fps)
    print(written)
    return 0


def main(argv: list[str] | None = None) -> int:
    register_all_custom_effects()
    args = _build_parser().parse_args(argv)
    if args.command in (None, "gui"):
        from ui.app import run

        return run()
    handlers = {
        "apply": _cmd_apply,
        "batch": _cmd_batch,
        "animate": _cmd_animate,
        "render": lambda a: _cmd_render(a.project, a.dest),
        "list-effects": _cmd_list_effects,
        "describe": _cmd_describe,
        "generate": _cmd_generate,
        "variations": _cmd_variations,
    }
    try:
        return handlers[args.command](args)
    except UsageError as exc:
        print(f"glitcher: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # noqa: BLE001 — malformed preset/project/image: message, no traceback
        print(f"glitcher: {type(exc).__name__}: {exc}" if not isinstance(exc, (OSError, ValueError)) else f"glitcher: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
