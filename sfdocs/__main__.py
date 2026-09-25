"""Allow `python -m sfdocs`."""
import sys

from .cli import main

sys.exit(main())
