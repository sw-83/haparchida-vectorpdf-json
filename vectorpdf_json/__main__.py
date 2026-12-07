# SPDX-License-Identifier: Apache-2.0
"""Module entrypoint: `python3 -m vectorpdf_json`."""

from __future__ import annotations

import sys

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
