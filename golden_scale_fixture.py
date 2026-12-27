"""Compatibility module. Implementation lives in sael.verification.golden_scale_fixture."""
import sys
from sael.verification import golden_scale_fixture as _implementation

sys.modules[__name__] = _implementation
