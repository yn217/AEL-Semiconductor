"""Compatibility module. Implementation lives in sael.verification.waveform."""
import sys
from sael.verification import waveform as _implementation

sys.modules[__name__] = _implementation
