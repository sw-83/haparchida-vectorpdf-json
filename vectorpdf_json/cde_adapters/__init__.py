# SPDX-License-Identifier: Apache-2.0
"""CDE adapters — scoped to buildingSMART openCDE Documents API (QOC-4)."""

from .opencde import OpenCDEClient, load_opencde_sidecar, normalize_opencde_metadata

__all__ = ["OpenCDEClient", "load_opencde_sidecar", "normalize_opencde_metadata"]
