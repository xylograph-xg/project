"""Host reads the sibling formula project through its existing Python query modules."""
import sys
from pathlib import Path

FORMULA = Path(__file__).resolve().parents[2] / "fomula"
if str(FORMULA) not in sys.path:
    sys.path.insert(0, str(FORMULA))
