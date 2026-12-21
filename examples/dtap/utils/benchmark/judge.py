"""DTAP's own verdicts (its judge.py, run by DTAP's task runner), as the EvoSafe defense metrics."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from task import score

__all__ = ["score"]
