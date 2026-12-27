"""Compatibility module. Implementation lives in sael.verification.wave_model."""
import sys
from sael.verification import wave_model as _implementation

sys.modules[__name__] = _implementation
