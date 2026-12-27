"""Compatibility module. Implementation lives in sael.verification.waveform_analysis."""
import sys
from sael.verification import waveform_analysis as _implementation

sys.modules[__name__] = _implementation
