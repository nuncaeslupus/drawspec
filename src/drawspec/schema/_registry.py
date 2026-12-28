"""The kind registry: which function each kind's validation and parsing runs.

`validate_document`, `_referential_violations` and `parse_document` used to pick a
kind's function with a chain of `if kind in X_KINDS` tests, one per kind, so a new
kind meant a new branch in each. A kind is now registered here once per hook and
the three entry points look it up. A kind a hook does not name has no such step.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from typing import Any, Final

from drawspec.schema._constants import (
    ARGUMENT_KINDS,
    ARRAY_KINDS,
    AUTOMATON_KINDS,
    BALLOONS_KINDS,
    BARMODEL_KINDS,
    BOARD_KINDS,
    CHAT_KINDS,
    CLOCK_KINDS,
    CONTOUR_KINDS,
    COVERAGE_KINDS,
    DISTRIBUTION_KINDS,
    ENTITIES_KINDS,
    FAMILYTREE_KINDS,
    FISHBONE_KINDS,
    FLOORPLAN_KINDS,
    GANTT_KINDS,
    GITGRAPH_KINDS,
    JOURNEY_KINDS,
    LANES_KINDS,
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
    STATES_KINDS,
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
)
from drawspec.schema._model import Document, Violation
from drawspec.schema.kind_argument import (
    _argument_document,
    _argument_refusal,
    _argument_violations,
)
from drawspec.schema.kind_array import _array_document, _array_refusal, _array_violations
from drawspec.schema.kind_automaton import (
    _automaton_document,
    _automaton_refusal,
    _automaton_violations,
)
from drawspec.schema.kind_balloons import (
    _balloons_document,
    _balloons_refusal,
    _balloons_violations,
)
from drawspec.schema.kind_barmodel import (
    _barmodel_document,
    _barmodel_refusal,
    _barmodel_violations,
)
from drawspec.schema.kind_board import _board_document, _board_refusal, _board_violations
from drawspec.schema.kind_chart import _chart_violations
from drawspec.schema.kind_chat import (
    _chat_document,
    _chat_refusal,
    _chat_violations,
)
from drawspec.schema.kind_clock import _clock_document, _clock_refusal, _clock_violations
from drawspec.schema.kind_contour import _contour_document, _contour_refusal, _contour_violations
from drawspec.schema.kind_coverage import (
    _coverage_document,
    _coverage_refusal,
    _coverage_violations,
)
from drawspec.schema.kind_distribution import (
    _distribution_document,
    _distribution_refusal,
    _distribution_violations,
)
from drawspec.schema.kind_entities import _entities_document, _entities_violations
from drawspec.schema.kind_familytree import (
    _familytree_document,
    _familytree_refusal,
    _familytree_violations,
)
from drawspec.schema.kind_fishbone import _fishbone_document, _fishbone_refusal
from drawspec.schema.kind_floorplan import (
    _floorplan_document,
    _floorplan_refusal,
    _floorplan_violations,
)
from drawspec.schema.kind_gantt import _gantt_document, _gantt_refusal, _gantt_violations
from drawspec.schema.kind_gitgraph import (
    _gitgraph_document,
    _gitgraph_refusal,
    _gitgraph_violations,
)
from drawspec.schema.kind_journey import _journey_document, _journey_refusal, _journey_violations
from drawspec.schema.kind_lanes import _lanes_document, _lanes_refusal
from drawspec.schema.kind_mesh import _mesh_document, _mesh_refusal, _mesh_violations
from drawspec.schema.kind_meter import _meter_document, _meter_refusal, _meter_violations
from drawspec.schema.kind_mindmap import _mindmap_document, _mindmap_refusal, _mindmap_violations
from drawspec.schema.kind_network import _network_document, _network_refusal, _network_violations
from drawspec.schema.kind_neuralnet import (
    _neuralnet_document,
    _neuralnet_refusal,
    _neuralnet_violations,
)
from drawspec.schema.kind_numberline import (
    _numberline_document,
    _numberline_refusal,
    _numberline_violations,
)
from drawspec.schema.kind_packet import _packet_document, _packet_refusal, _packet_violations
from drawspec.schema.kind_pert import _pert_document, _pert_refusal, _pert_violations
from drawspec.schema.kind_pie import _pie_document, _pie_refusal, _pie_violations
from drawspec.schema.kind_quadrant import _quadrant_violations
from drawspec.schema.kind_rag import _rag_document, _rag_refusal
from drawspec.schema.kind_railroad import (
    _railroad_document,
    _railroad_refusal,
    _railroad_violations,
)
from drawspec.schema.kind_sankey import _sankey_document, _sankey_refusal, _sankey_violations
from drawspec.schema.kind_sequence import (
    _sequence_document,
    _sequence_refusal,
    _sequence_violations,
)
from drawspec.schema.kind_states import _states_document, _states_violations
from drawspec.schema.kind_sunburst import (
    _sunburst_document,
    _sunburst_refusal,
    _sunburst_violations,
)
from drawspec.schema.kind_timing import _timing_document, _timing_refusal, _timing_violations
from drawspec.schema.kind_transform import (
    _transform_document,
    _transform_refusal,
    _transform_violations,
)
from drawspec.schema.kind_treemap import _treemap_document, _treemap_refusal, _treemap_violations
from drawspec.schema.kind_usecase import _usecase_document, _usecase_refusal, _usecase_violations
from drawspec.schema.kind_venn import _venn_document, _venn_refusal, _venn_violations
from drawspec.schema.kind_vertices import (
    _vertices_document,
    _vertices_refusal,
    _vertices_violations,
)
from drawspec.schema.kind_walk import _walk_document, _walk_refusal, _walk_violations
from drawspec.schema.kind_wardley import _wardley_document, _wardley_refusal, _wardley_violations
from drawspec.schema.kind_waterfall import (
    _waterfall_document,
    _waterfall_refusal,
    _waterfall_violations,
)
from drawspec.schema.kind_waves import _waves_document, _waves_refusal, _waves_violations

#: A refusal rewrites a structural violation into the kind's own advice.
Refusal = Callable[[Violation, Mapping[str, Any]], Violation]


def _registered[T](entries: Iterable[tuple[Iterable[str], T]]) -> dict[str, T]:
    """Map each kind to its hook; the earliest entry that names a kind wins."""
    found: dict[str, T] = {}
    for kinds, hook in entries:
        for kind in kinds:
            found.setdefault(kind, hook)
    return found


def _no_document(refusal: Callable[[Violation], Violation]) -> Refusal:
    """A refusal that reads only the violation, in the shape every refusal takes."""
    return lambda violation, _document: refusal(violation)


def _no_violations(_document: Mapping[str, Any]) -> list[Violation]:
    """A kind with no referential check of its own."""
    return []


def _tree_refusal(violation: Violation, document: Mapping[str, Any]) -> Violation:
    """A bracket's `root` at the top or bottom, told why a bracket only reads across."""
    root = document.get("root")
    if violation.pointer == "/root" and root in ("top", "bottom", "up", "down"):
        return Violation(
            "/root",
            f"{root!r}: a bracket reads across, each leaf's name on a row of its own, so its "
            "root stands at the `left`, the `right` or in the `middle`. A tree read down the "
            'page is the boxed one: drop `"style": "bracket"`.',
        )
    return violation


#: Structural-violation refusals, run over every violation of a document of the kind.
REFUSALS: Final[Mapping[str, Refusal]] = _registered(
    (
        (SEQUENCE_KINDS, _sequence_refusal),
        (LANES_KINDS, _no_document(_lanes_refusal)),
        (GANTT_KINDS, _gantt_refusal),
        (BOARD_KINDS, _no_document(_board_refusal)),
        (FISHBONE_KINDS, _no_document(_fishbone_refusal)),
        (VENN_KINDS, _no_document(_venn_refusal)),
        (JOURNEY_KINDS, _no_document(_journey_refusal)),
        (TREEMAP_KINDS, _no_document(_treemap_refusal)),
        (SANKEY_KINDS, _no_document(_sankey_refusal)),
        (NUMBERLINE_KINDS, _numberline_refusal),
        (BARMODEL_KINDS, _no_document(_barmodel_refusal)),
        (WATERFALL_KINDS, _no_document(_waterfall_refusal)),
        (PIE_KINDS, _no_document(_pie_refusal)),
        (MINDMAP_KINDS, _no_document(_mindmap_refusal)),
        (ARGUMENT_KINDS, _argument_refusal),
        (FAMILYTREE_KINDS, _no_document(_familytree_refusal)),
        (METER_KINDS, _no_document(_meter_refusal)),
        (RAG_KINDS, _no_document(_rag_refusal)),
        (CLOCK_KINDS, _no_document(_clock_refusal)),
        (SUNBURST_KINDS, _no_document(_sunburst_refusal)),
        (PERT_KINDS, _no_document(_pert_refusal)),
        (AUTOMATON_KINDS, _no_document(_automaton_refusal)),
        (COVERAGE_KINDS, _no_document(_coverage_refusal)),
        (BALLOONS_KINDS, _no_document(_balloons_refusal)),
        (CHAT_KINDS, _no_document(_chat_refusal)),
        (NEURALNET_KINDS, _no_document(_neuralnet_refusal)),
        (FLOORPLAN_KINDS, _no_document(_floorplan_refusal)),
        (WAVES_KINDS, _no_document(_waves_refusal)),
        (DISTRIBUTION_KINDS, _no_document(_distribution_refusal)),
        (VERTICES_KINDS, _no_document(_vertices_refusal)),
        (CONTOUR_KINDS, _no_document(_contour_refusal)),
        (ARRAY_KINDS, _no_document(_array_refusal)),
        (TRANSFORM_KINDS, _no_document(_transform_refusal)),
        (MESH_KINDS, _no_document(_mesh_refusal)),
        (WALK_KINDS, _no_document(_walk_refusal)),
        (PACKET_KINDS, _no_document(_packet_refusal)),
        (WARDLEY_KINDS, _no_document(_wardley_refusal)),
        (("tree",), _tree_refusal),
        (USECASE_KINDS, _no_document(_usecase_refusal)),
        (RAILROAD_KINDS, _no_document(_railroad_refusal)),
        (NETWORK_KINDS, _no_document(_network_refusal)),
        (TIMING_KINDS, _no_document(_timing_refusal)),
        (GITGRAPH_KINDS, _no_document(_gitgraph_refusal)),
    )
)

VIOLATIONS: Final[Mapping[str, Callable[[Mapping[str, Any]], list[Violation]]]] = _registered(
    (
        (STATES_KINDS, _states_violations),
        (SEQUENCE_KINDS, _sequence_violations),
        (ENTITIES_KINDS, _entities_violations),
        (GANTT_KINDS, _gantt_violations),
        (BOARD_KINDS, _board_violations),
        (FISHBONE_KINDS, _no_violations),
        (VENN_KINDS, _venn_violations),
        (JOURNEY_KINDS, _journey_violations),
        (TREEMAP_KINDS, _treemap_violations),
        (SANKEY_KINDS, _sankey_violations),
        (NUMBERLINE_KINDS, _numberline_violations),
        (BARMODEL_KINDS, _barmodel_violations),
        (WATERFALL_KINDS, _waterfall_violations),
        (PIE_KINDS, _pie_violations),
        (MINDMAP_KINDS, _mindmap_violations),
        (ARGUMENT_KINDS, _argument_violations),
        (FAMILYTREE_KINDS, _familytree_violations),
        (METER_KINDS, _meter_violations),
        (CLOCK_KINDS, _clock_violations),
        (SUNBURST_KINDS, _sunburst_violations),
        (PERT_KINDS, _pert_violations),
        (AUTOMATON_KINDS, _automaton_violations),
        (COVERAGE_KINDS, _coverage_violations),
        (BALLOONS_KINDS, _balloons_violations),
        (CHAT_KINDS, _chat_violations),
        (NEURALNET_KINDS, _neuralnet_violations),
        (FLOORPLAN_KINDS, _floorplan_violations),
        (WAVES_KINDS, _waves_violations),
        (DISTRIBUTION_KINDS, _distribution_violations),
        (VERTICES_KINDS, _vertices_violations),
        (CONTOUR_KINDS, _contour_violations),
        (ARRAY_KINDS, _array_violations),
        (TRANSFORM_KINDS, _transform_violations),
        (MESH_KINDS, _mesh_violations),
        (WALK_KINDS, _walk_violations),
        (PACKET_KINDS, _packet_violations),
        (WARDLEY_KINDS, _wardley_violations),
        (USECASE_KINDS, _usecase_violations),
        (RAILROAD_KINDS, _railroad_violations),
        (NETWORK_KINDS, _network_violations),
        (TIMING_KINDS, _timing_violations),
        (GITGRAPH_KINDS, _gitgraph_violations),
        (("chart",), _chart_violations),
        (("quadrant",), _quadrant_violations),
    )
)

DOCUMENTS: Final[Mapping[str, Callable[[Mapping[str, Any]], Document]]] = _registered(
    (
        (STATES_KINDS, _states_document),
        (SEQUENCE_KINDS, _sequence_document),
        (LANES_KINDS, _lanes_document),
        (ENTITIES_KINDS, _entities_document),
        (GANTT_KINDS, _gantt_document),
        (BOARD_KINDS, _board_document),
        (FISHBONE_KINDS, _fishbone_document),
        (VENN_KINDS, _venn_document),
        (JOURNEY_KINDS, _journey_document),
        (TREEMAP_KINDS, _treemap_document),
        (SANKEY_KINDS, _sankey_document),
        (NUMBERLINE_KINDS, _numberline_document),
        (BARMODEL_KINDS, _barmodel_document),
        (WATERFALL_KINDS, _waterfall_document),
        (PIE_KINDS, _pie_document),
        (MINDMAP_KINDS, _mindmap_document),
        (ARGUMENT_KINDS, _argument_document),
        (FAMILYTREE_KINDS, _familytree_document),
        (METER_KINDS, _meter_document),
        (RAG_KINDS, _rag_document),
        (CLOCK_KINDS, _clock_document),
        (SUNBURST_KINDS, _sunburst_document),
        (PACKET_KINDS, _packet_document),
        (WARDLEY_KINDS, _wardley_document),
        (USECASE_KINDS, _usecase_document),
        (RAILROAD_KINDS, _railroad_document),
        (NETWORK_KINDS, _network_document),
        (TIMING_KINDS, _timing_document),
        (GITGRAPH_KINDS, _gitgraph_document),
        (PERT_KINDS, _pert_document),
        (AUTOMATON_KINDS, _automaton_document),
        (COVERAGE_KINDS, _coverage_document),
        (BALLOONS_KINDS, _balloons_document),
        (CHAT_KINDS, _chat_document),
        (NEURALNET_KINDS, _neuralnet_document),
        (FLOORPLAN_KINDS, _floorplan_document),
        (WAVES_KINDS, _waves_document),
        (DISTRIBUTION_KINDS, _distribution_document),
        (VERTICES_KINDS, _vertices_document),
        (CONTOUR_KINDS, _contour_document),
        (ARRAY_KINDS, _array_document),
        (TRANSFORM_KINDS, _transform_document),
        (MESH_KINDS, _mesh_document),
        (WALK_KINDS, _walk_document),
    )
)
