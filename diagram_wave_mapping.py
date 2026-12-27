"""Compatibility module. Implementation lives in sael.combination.diagram_wave_mapping."""
import sys
from sael.combination import diagram_wave_mapping as _implementation

sys.modules[__name__] = _implementation
