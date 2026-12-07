# SPDX-License-Identifier: Apache-2.0
"""PDF extraction backends (Apache-2.0 core `pypdf` + optional `pymupdf` plugin)."""

from .base import BackendDocumentExtraction, BackendPageExtraction, BackendUnavailableError, PDFBackend
from .dual import DualExtractionResult, run_extraction
from .pymupdf_optional import PyMuPdfOptionalBackend, is_available as pymupdf_available
from .pypdf_backend import PyPdfBackend

__all__ = [
    "BackendDocumentExtraction",
    "BackendPageExtraction",
    "BackendUnavailableError",
    "DualExtractionResult",
    "PDFBackend",
    "PyMuPdfOptionalBackend",
    "PyPdfBackend",
    "pymupdf_available",
    "run_extraction",
]
