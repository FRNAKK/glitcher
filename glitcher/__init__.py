"""Glitcher core: effect framework + processing pipeline."""

# Single source of the version: the frozen Glitcher.exe carries no package
# metadata, so reading it from importlib.metadata showed "dev" there.
# pyproject.toml must say the same (tests/test_version.py checks it).
__version__ = "0.85"

from glitcher.base import (
    EFFECT_CATEGORIES,
    BaseEffect,
    BoolParam,
    EnumParam,
    FloatParam,
    IntParam,
    Param,
)
from glitcher.mood import MOODS, Mood, format_recipe, generate_pipeline, parse_recipe
from glitcher.pipeline import Pipeline, PipelineStep
from glitcher.randomize import randomize_values, reroll_unlocked
from glitcher.registry import all_effects, get_effect, register_effect
from glitcher.serialize import (
    document_from_dict,
    document_to_dict,
    load_pipeline,
    pipeline_from_dict,
    pipeline_to_dict,
    pipeline_to_text,
    save_pipeline,
    snapshot_document,
)

__all__ = [
    "__version__",
    "EFFECT_CATEGORIES",
    "BaseEffect",
    "BoolParam",
    "EnumParam",
    "FloatParam",
    "IntParam",
    "MOODS",
    "Mood",
    "Param",
    "Pipeline",
    "PipelineStep",
    "all_effects",
    "document_from_dict",
    "document_to_dict",
    "format_recipe",
    "generate_pipeline",
    "get_effect",
    "load_pipeline",
    "parse_recipe",
    "pipeline_from_dict",
    "pipeline_to_dict",
    "pipeline_to_text",
    "randomize_values",
    "register_effect",
    "reroll_unlocked",
    "save_pipeline",
    "snapshot_document",
]
