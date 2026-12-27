"""Compatibility module. Implementation lives in sael.verification.reference_scoreboard."""
import sys
from sael.verification import reference_scoreboard as _implementation

sys.modules[__name__] = _implementation
