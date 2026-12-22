"""Allow ``python -m corrobora_engine``."""

import sys

from corrobora_engine.cli import main

if __name__ == "__main__":
    sys.exit(main())
