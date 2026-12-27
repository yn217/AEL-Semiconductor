"""Compatibility module. Implementation lives in sael.analysis.stimulus_conformance."""
import sys
from sael.analysis import stimulus_conformance as _implementation

sys.modules[__name__] = _implementation
