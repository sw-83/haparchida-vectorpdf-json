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
    (re.compile(r"^a(?:[-_\s]|$)|(^|[-_\s])(arc|arch|architektur)([-_\s]|$)", re.I), "architecture"),
    (re.compile(r"^s(?:[-_\s]|$)|(^|[-_\s])(str|stat|tragwerk)([-_\s]|$)", re.I), "structural"),
    (re.compile(r"^[me](?:[-_\s]|$)|(^|[-_\s])(mep|hvac|tga|hls|elt)([-_\s]|$)", re.I), "mep"),
    (re.compile(r"^f(?:[-_\s]|$)|(^|[-_\s])(fire|brand|bsk|brandschutz)([-_\s]|$)", re.I), "fire_safety"),
    (re.compile(r"^c(?:[-_\s]|$)|(^|[-_\s])(civ|site|lage|aussen|landscape)([-_\s]|$)", re.I), "site_civil"),
    (re.compile(r"^g(?:[-_\s]|$)|(^|[-_\s])(gen|anno|sheet|plankopf|title)([-_\s]|$)", re.I), "documentation"),
]

_GROUP_RULES: list[tuple[re.Pattern[str], str, str]] = [
    (re.compile(r"(?<![A-Za-z])(walls?|waende|wände|wand|mauer\w*|stuetz\w*|stütz\w*|cols?|columns?|outline)(?![A-Za-z])", re.I), "cut_geometry", "walls_structure"),
    (re.compile(r"(?<![A-Za-z])(rebar\w*|bewehr\w*|links|buegel|bügel|steel|stahl\w*)(?![A-Za-z])", re.I), "reinforcement", "structural_reinforcement"),
    (re.compile(r"(?<![A-Za-z])(doors?|tuer\w*|tür\w*|wins?|windows?|fenster\w*|openings?)(?![A-Za-z])", re.I), "opening_symbol", "doors_windows"),
    (re.compile(r"(?<![A-Za-z])(dims?|dimensions?|mass\w*|maß\w*|bema\w*|kote\w*|elev\w*|hoehe\w*|höhe\w*)(?![A-Za-z])", re.I), "dimension_annotation", "dimensions_levels"),
    (re.compile(r"(?<![A-Za-z])(grids?|achs\w*|axis|axes|raster)(?![A-Za-z])", re.I), "reference_axis", "grid_axes"),
    (re.compile(r"(?<![A-Za-z])(revs?|revisions?|clouds?|wolke\w*|aender\w*|änder\w*|index)(?![A-Za-z])", re.I), "revision_markup", "revisions"),
    (re.compile(r"(?<![A-Za-z])(texts?|txt|notes?|hinweis\w*|labels?|raeume|räume|raum\w*|rooms?|stamps?)(?![A-Za-z])", re.I), "text_annotation", "annotations_rooms"),
    (re.compile(r"(?<![A-Za-z])(hatch\w*|schraff\w*|fills?|patterns?|mats?|materials?)(?![A-Za-z])", re.I), "material_hatch", "hatches_materials"),
    (re.compile(r"(?<![A-Za-z])(leg|legends?|legende\w*|symbols?|key)(?![A-Za-z])", re.I), "legend_entry", "legend"),
    (re.compile(r"(?<![A-Za-z])(titles?|titleblock|title_block|plankopf|borders?|frames?|rahmen)(?![A-Za-z])", re.I), "sheet_frame", "title_block_frame"),
    (re.compile(r"(?<![A-Za-z])(scratch|internal|temp|help|hilf\w*|noplot|defpoints)(?![A-Za-z])", re.I), "non_plot_auxiliary", "auxiliary_hidden"),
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
