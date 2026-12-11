"""``python -m glitcher`` — same entry as the ``glitcher`` command."""

from __future__ import annotations

import sys

from glitcher.cli import main

if __name__ == "__main__":
    sys.exit(main())
