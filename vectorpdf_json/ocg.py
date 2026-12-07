# SPDX-License-Identifier: Apache-2.0
"""Deterministic 3-level CAD OCG layer normalizer.

Normalizes PDF Optional Content Group (OCG) names from common CAD/BIM exporters
(Archicad, Revit, AutoCAD AIA/ISO 13567, Allplan, DIN 276) into:
  1. primitive_class
  2. functional_group
  3. operational_domain
"""

from __future__ import annotations

import re

from .models import OCGLayer


_DOMAIN_RULES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"(^|[-_\s])(a|arc|arch|architektur)([-_\s]|$)", re.I), "architecture"),
    (re.compile(r"(^|[-_\s])(s|str|stat|tragwerk)([-_\s]|$)", re.I), "structural"),
    (re.compile(r"(^|[-_\s])(m|mep|hvac|tga|hls|elt|e)([-_\s]|$)", re.I), "mep"),
    (re.compile(r"(^|[-_\s])(f|fire|brand|bsk|brandschutz)([-_\s]|$)", re.I), "fire_safety"),
    (re.compile(r"(^|[-_\s])(c|civ|site|lage|aussen|landscape)([-_\s]|$)", re.I), "site_civil"),
    (re.compile(r"(^|[-_\s])(g|gen|anno|sheet|plankopf|title)([-_\s]|$)", re.I), "documentation"),
]

_GROUP_RULES: list[tuple[re.Pattern[str], str, str]] = [
    (re.compile(r"(wall|wand|mauer|stuetze|col|outline)", re.I), "cut_geometry", "walls_structure"),
    (re.compile(r"(rebar|bewehr|links|buegel|bügel|steel|stahl)", re.I), "reinforcement", "structural_reinforcement"),
    (re.compile(r"(door|tuer|tür|win|fenster|opening)", re.I), "opening_symbol", "doors_windows"),
    (re.compile(r"(dim|mass|bema|kote|elev|hoehe|höhe)", re.I), "dimension_annotation", "dimensions_levels"),
    (re.compile(r"(grid|achs|axis|raster)", re.I), "reference_axis", "grid_axes"),
    (re.compile(r"(rev|cloud|wolke|aender|änder|index)", re.I), "revision_markup", "revisions"),
    (re.compile(r"(text|txt|note|hinweis|label|raum|room|stamp)", re.I), "text_annotation", "annotations_rooms"),
    (re.compile(r"(hatch|schraff|fill|pattern|mat)", re.I), "material_hatch", "hatches_materials"),
    (re.compile(r"(leg|legend|symbol|key)", re.I), "legend_entry", "legend"),
    (re.compile(r"(title|plankopf|border|frame|rahmen)", re.I), "sheet_frame", "title_block_frame"),
    (re.compile(r"(scratch|internal|temp|help|hilf|noplot|defpoints)", re.I), "non_plot_auxiliary", "auxiliary_hidden"),
]


def classify_ocg_layer(layer: OCGLayer) -> OCGLayer:
    """Populate 3-level taxonomy fields on an OCGLayer in place."""
    name = layer.name.strip()
    domain = "general"
    for pat, dom in _DOMAIN_RULES:
        if pat.search(name):
            domain = dom
            break

    prim_class = "unclassified"
    func_group = "unclassified"
    for pat, pcls, fgrp in _GROUP_RULES:
        if pat.search(name):
            prim_class = pcls
            func_group = fgrp
            break

    layer.operational_domain = domain
    layer.primitive_class = prim_class
    layer.functional_group = func_group
    return layer


def classify_ocg_layers(layers: list[OCGLayer]) -> list[OCGLayer]:
    return [classify_ocg_layer(layer) for layer in layers]
