"""Development-only paths for cross-repository contract and copy-parity checks."""
import os
from pathlib import Path

HERE = Path(__file__).resolve().parent
CHECKOUT = Path(os.environ.get('LIFEOS_CORE_CHECKOUT', HERE.parents[3] / 'lifeos')).resolve()
ROOT = CHECKOUT / 'lifeos'
CLI = CHECKOUT / 'bin/lifeos'
