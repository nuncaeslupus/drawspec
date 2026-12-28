"""Document to `Scene`, one module per rendering family.

`scene_for` is the dispatch: it picks the family from the document's kind, which
is the only place in drawspec that knows which families exist. Everything
downstream of it sees a `Scene` and nothing else.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Final

from drawspec.charts import chart_scene
from drawspec.errors import DrawspecError
from drawspec.kinds.argument import argument_scene
from drawspec.kinds.array import array_scene
from drawspec.kinds.automaton import automaton_scene, automaton_text
from drawspec.kinds.balloons import balloons_scene, balloons_text
from drawspec.kinds.barmodel import barmodel_scene
from drawspec.kinds.board import board_scene, board_text
from drawspec.kinds.bracket import bracket_scene
from drawspec.kinds.chat import chat_scene, chat_text
from drawspec.kinds.clock import clock_scene
from drawspec.kinds.common import box_primitives, captioned, outline, text_runs
from drawspec.kinds.contour import contour_scene
from drawspec.kinds.coverage import coverage_scene
from drawspec.kinds.cycle import cycle_scene
from drawspec.kinds.distribution import distribution_scene
from drawspec.kinds.entities import entities_scene
from drawspec.kinds.familytree import familytree_scene
from drawspec.kinds.files import files_scene, files_text
from drawspec.kinds.fishbone import fishbone_scene
from drawspec.kinds.floorplan import floorplan_scene
from drawspec.kinds.gantt import gantt_scene, gantt_text
from drawspec.kinds.gitgraph import gitgraph_scene, gitgraph_text
from drawspec.kinds.graph import DRAWN_KINDS, graph_scene
from drawspec.kinds.graphtext import graph_text, tree_graph_text
from drawspec.kinds.grid import grid_scene, stack_text, timeline_text
from drawspec.kinds.journey import journey_scene
from drawspec.kinds.mesh import mesh_scene
from drawspec.kinds.meter import meter_scene, meter_text
from drawspec.kinds.mindmap import mindmap_scene
from drawspec.kinds.network import network_scene, network_text
from drawspec.kinds.neuralnet import neuralnet_scene, neuralnet_text
from drawspec.kinds.numberline import numberline_scene
from drawspec.kinds.packet import packet_scene, packet_text
from drawspec.kinds.pert import pert_scene, pert_text
from drawspec.kinds.pie import pie_scene
from drawspec.kinds.rag import rag_scene, rag_text
from drawspec.kinds.railroad import railroad_scene, railroad_text
from drawspec.kinds.sankey import sankey_scene
from drawspec.kinds.sequence import sequence_scene, sequence_text
from drawspec.kinds.shape import shape_scene
from drawspec.kinds.sunburst import sunburst_scene
from drawspec.kinds.timing import timing_scene, timing_text
from drawspec.kinds.transform import transform_scene
from drawspec.kinds.treemap import treemap_scene
from drawspec.kinds.usecase import usecase_scene
from drawspec.kinds.venn import venn_scene
from drawspec.kinds.vertices import vertices_scene
from drawspec.kinds.walk import walk_scene
from drawspec.kinds.wardley import wardley_scene
from drawspec.kinds.waterfall import waterfall_scene
from drawspec.kinds.waves import waves_scene
from drawspec.scene import Scene
from drawspec.schema import (
    ARGUMENT_KINDS,
    ARRAY_KINDS,
    AUTOMATON_KINDS,
    BALLOONS_KINDS,
    BARMODEL_KINDS,
    BOARD_KINDS,
    CHART_KINDS,
    CHAT_KINDS,
    CLOCK_KINDS,
    CONTOUR_KINDS,
    COVERAGE_KINDS,
    DISTRIBUTION_KINDS,
    ENTITIES_KINDS,
    FAMILYTREE_KINDS,
    FILES_KINDS,
    FISHBONE_KINDS,
    FLOORPLAN_KINDS,
    GANTT_KINDS,
    GITGRAPH_KINDS,
    GRID_KINDS,
    JOURNEY_KINDS,
    MESH_KINDS,
    METER_KINDS,
    MINDMAP_KINDS,
    NETWORK_KINDS,
    NEURALNET_KINDS,
    NUMBERLINE_KINDS,
    PACKET_KINDS,
    PERT_KINDS,
    PIE_KINDS,
    RAG_KINDS,
    RAILROAD_KINDS,
    SANKEY_KINDS,
    SEQUENCE_KINDS,
    SHAPE_KINDS,
    SUNBURST_KINDS,
    TIMING_KINDS,
    TRANSFORM_KINDS,
    TREEMAP_KINDS,
    USECASE_KINDS,
    VENN_KINDS,
    VERTICES_KINDS,
    WALK_KINDS,
    WARDLEY_KINDS,
    WATERFALL_KINDS,
    WAVES_KINDS,
    Document,
)
from drawspec.text.measure import TextMeasurer
from drawspec.theme import Theme

#: Kinds that have a renderer. The document schema accepts all nine; the ones
#: absent here are the tasks still to come, and asking for one says so rather
#: than failing obscurely.
IMPLEMENTED: tuple[str, ...] = (
    *GRID_KINDS,
    *SHAPE_KINDS,
    *CHART_KINDS,
    *FILES_KINDS,
    *DRAWN_KINDS,
    *SEQUENCE_KINDS,
    *ENTITIES_KINDS,
    *GANTT_KINDS,
    *BOARD_KINDS,
    *FISHBONE_KINDS,
    *VENN_KINDS,
    *JOURNEY_KINDS,
    *TREEMAP_KINDS,
    *SANKEY_KINDS,
    *NUMBERLINE_KINDS,
    *BARMODEL_KINDS,
    *WATERFALL_KINDS,
    *PIE_KINDS,
    *MINDMAP_KINDS,
    *ARGUMENT_KINDS,
    *FAMILYTREE_KINDS,
    *METER_KINDS,
    *RAG_KINDS,
    *CLOCK_KINDS,
    *SUNBURST_KINDS,
    *WARDLEY_KINDS,
    *NETWORK_KINDS,
    *TIMING_KINDS,
    *GITGRAPH_KINDS,
    *RAILROAD_KINDS,
    *USECASE_KINDS,
    *PACKET_KINDS,
    *PERT_KINDS,
    *AUTOMATON_KINDS,
    *NEURALNET_KINDS,
    *FLOORPLAN_KINDS,
    *WAVES_KINDS,
    *DISTRIBUTION_KINDS,
    *VERTICES_KINDS,
    *CONTOUR_KINDS,
    *ARRAY_KINDS,
    *TRANSFORM_KINDS,
    *MESH_KINDS,
    *WALK_KINDS,
    *COVERAGE_KINDS,
    *BALLOONS_KINDS,
    *CHAT_KINDS,
    "cycle",
)


#: The kinds with a text form, and the function that draws each. Phase 1's
#: kinds are a direct reading of a layout that already sits on rows and columns;
#: phase 2's graph kinds are placed by the layered engine and routed on cells
#: (`kinds.graphtext`). The kinds whose message is area, angle or curve never get
#: one — their data is already the table a reader wants.
TEXT_FORMS: Final[dict[str, Callable[[Document, int, str], str]]] = {
    "files": files_text,
    "tree": tree_graph_text,
    "sequence": sequence_text,
    "gantt": gantt_text,
    "timeline": timeline_text,
    "board": board_text,
    "stack": stack_text,
    "rag": rag_text,
    "meter": meter_text,
    "network": network_text,
    "timing": timing_text,
    "gitgraph": gitgraph_text,
    "railroad": railroad_text,
    "packet": packet_text,
    "flow": graph_text,
    "states": graph_text,
    "lanes": graph_text,
    "pert": pert_text,
    "automaton": automaton_text,
    "neuralnet": neuralnet_text,
    "balloons": balloons_text,
    "chat": chat_text,
}

#: The kinds `render --format text` draws, in the order the refusal lists them.
TEXT_KINDS: Final = tuple(TEXT_FORMS)


def text_for(document: Document, width: int, charset: str) -> str:
    """`document` as plain text, by the text form its kind owns. See `render_text`."""
    return TEXT_FORMS[document.kind](document, width, charset)


#: The scene function each kind draws with, the earliest family that names a kind
#: winning. A kind absent here is a graph kind (`DRAWN_KINDS`) or the bracket tree.
_SCENES: Final[dict[str, Callable[[Document, Theme, TextMeasurer], Scene]]] = {}
for _kinds, _scene in (
    (GRID_KINDS, grid_scene),
    (SHAPE_KINDS, shape_scene),
    (CHART_KINDS, chart_scene),
    (FILES_KINDS, files_scene),
    (SEQUENCE_KINDS, sequence_scene),
    (ENTITIES_KINDS, entities_scene),
    (GANTT_KINDS, gantt_scene),
    (BOARD_KINDS, board_scene),
    (FISHBONE_KINDS, fishbone_scene),
    (VENN_KINDS, venn_scene),
    (JOURNEY_KINDS, journey_scene),
    (TREEMAP_KINDS, treemap_scene),
    (SANKEY_KINDS, sankey_scene),
    (NUMBERLINE_KINDS, numberline_scene),
    (BARMODEL_KINDS, barmodel_scene),
    (PIE_KINDS, pie_scene),
    (WATERFALL_KINDS, waterfall_scene),
    (MINDMAP_KINDS, mindmap_scene),
    (ARGUMENT_KINDS, argument_scene),
    (FAMILYTREE_KINDS, familytree_scene),
    (METER_KINDS, meter_scene),
    (RAG_KINDS, rag_scene),
    (CLOCK_KINDS, clock_scene),
    (SUNBURST_KINDS, sunburst_scene),
    (WARDLEY_KINDS, wardley_scene),
    (NETWORK_KINDS, network_scene),
    (TIMING_KINDS, timing_scene),
    (GITGRAPH_KINDS, gitgraph_scene),
    (RAILROAD_KINDS, railroad_scene),
    (USECASE_KINDS, usecase_scene),
    (PACKET_KINDS, packet_scene),
    (PERT_KINDS, pert_scene),
    (AUTOMATON_KINDS, automaton_scene),
    (COVERAGE_KINDS, coverage_scene),
    (BALLOONS_KINDS, balloons_scene),
    (CHAT_KINDS, chat_scene),
    (NEURALNET_KINDS, neuralnet_scene),
    (FLOORPLAN_KINDS, floorplan_scene),
    (WAVES_KINDS, waves_scene),
    (DISTRIBUTION_KINDS, distribution_scene),
    (VERTICES_KINDS, vertices_scene),
    (CONTOUR_KINDS, contour_scene),
    (ARRAY_KINDS, array_scene),
    (TRANSFORM_KINDS, transform_scene),
    (MESH_KINDS, mesh_scene),
    (WALK_KINDS, walk_scene),
    # A cycle is a parametric template, not a graph layout — see D-1.
    (("cycle",), cycle_scene),
):
    for _kind in _kinds:
        _SCENES.setdefault(_kind, _scene)
del _kinds, _scene, _kind


def scene_for(document: Document, theme: Theme, measurer: TextMeasurer) -> Scene:
    """Render `document` to a `Scene` with the family its kind selects.

    The document's `caption` is added here rather than in each family, for the
    same reason `centred` lives in one place: it belongs to the whole diagram, so
    a family that forgot it would be wrong in a way only a reader with two
    documents open could see. It happens inside the fit, so a caption too wide
    for the canvas shrinks the diagram like anything else that will not fit.

    Raises:
        DrawspecError: the kind is valid but has no renderer yet.
        FitError: the content cannot fit at this type scale.
    """
    return captioned(_drawn(document, theme, measurer), document.caption, theme, measurer)


def _drawn(document: Document, theme: Theme, measurer: TextMeasurer) -> Scene:
    scene = _SCENES.get(document.kind)
    if scene is not None:
        return scene(document, theme, measurer)
    if document.kind == "tree" and document.tree_style == "bracket":
        return bracket_scene(document, theme, measurer)
    if document.kind in DRAWN_KINDS:
        return graph_scene(document, theme, measurer)
    raise DrawspecError(
        f"kind {document.kind!r} is valid but drawspec cannot render it yet; "
        f"implemented so far: {', '.join(sorted(IMPLEMENTED))}"
    )


__all__ = [
    "IMPLEMENTED",
    "TEXT_FORMS",
    "TEXT_KINDS",
    "argument_scene",
    "array_scene",
    "automaton_scene",
    "balloons_scene",
    "barmodel_scene",
    "board_scene",
    "box_primitives",
    "bracket_scene",
    "captioned",
    "chat_scene",
    "chat_text",
    "clock_scene",
    "contour_scene",
    "coverage_scene",
    "cycle_scene",
    "distribution_scene",
    "entities_scene",
    "familytree_scene",
    "files_scene",
    "fishbone_scene",
    "floorplan_scene",
    "gantt_scene",
    "gitgraph_scene",
    "graph_scene",
    "journey_scene",
    "mesh_scene",
    "meter_scene",
    "mindmap_scene",
    "network_scene",
    "neuralnet_scene",
    "numberline_scene",
    "outline",
    "packet_scene",
    "pert_scene",
    "pie_scene",
    "rag_scene",
    "railroad_scene",
    "sankey_scene",
    "scene_for",
    "sequence_scene",
    "shape_scene",
    "sunburst_scene",
    "text_for",
    "text_runs",
    "timing_scene",
    "transform_scene",
    "treemap_scene",
    "usecase_scene",
    "venn_scene",
    "vertices_scene",
    "walk_scene",
    "wardley_scene",
    "waterfall_scene",
    "waves_scene",
]
