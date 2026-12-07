# SPDX-License-Identifier: Apache-2.0
"""haparchida-vectorpdf-json — Semantic architectural vector-PDF converter for AI agents."""

from .converter import convert_pdf
from .models import SCHEMA_VERSION, DrawingDocument

__version__ = "0.1.0"
__all__ = ["SCHEMA_VERSION", "DrawingDocument", "convert_pdf", "__version__"]
