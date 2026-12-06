#!/usr/bin/env python3
"""brainkit entry point. Hooks and the MCP server call this file; no package install is needed."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from brainkit.__main__ import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
