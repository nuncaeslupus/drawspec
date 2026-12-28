"""drawspec — declarative diagram spec to clean, themeable SVG."""

from __future__ import annotations

from drawspec.emit import check_embedding_safety, emit, outline
from drawspec.errors import (
    DeadlineError,
    DocumentError,
    DrawspecError,
    EmitError,
    ExportError,
    FitError,
    FontSubstitutionWarning,
    ThemeError,
)
from drawspec.export import render_png
from drawspec.geometry import Box, Fitted, fit, normalise, size_box
from drawspec.render import render, render_document, render_file, render_text, scene_document
from drawspec.scene import Ellipse, Item, Path, Polygon, Rect, Scene, TextLine, TextRun
from drawspec.schema import Document, load_document, parse_document, validate_document
from drawspec.theme import Theme, load_theme

__version__ = "0.10.0"

__all__ = [
    "Box",
    "DeadlineError",
    "Document",
    "DocumentError",
    "DrawspecError",
    "Ellipse",
    "EmitError",
    "ExportError",
    "FitError",
    "Fitted",
    "FontSubstitutionWarning",
    "Item",
    "Path",
    "Polygon",
    "Rect",
    "Scene",
    "TextLine",
    "TextRun",
    "Theme",
    "ThemeError",
    "__version__",
    "check_embedding_safety",
    "emit",
    "fit",
    "load_document",
    "load_theme",
    "normalise",
    "outline",
    "parse_document",
    "render",
    "render_document",
    "render_file",
    "render_png",
    "render_text",
    "scene_document",
    "size_box",
    "validate_document",
]
