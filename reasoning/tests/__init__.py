"""Regression tests for the reasoning entry points and research modules."""
import sys

from research_paths import ROOT

# The dispatch CLI scripts import one another as sibling modules.
sys.path.insert(0, str(ROOT / "skills/gemini-research-dispatch/scripts"))
