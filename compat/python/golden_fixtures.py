"""Compatibility module. Implementation lives in sael.verification.golden_fixtures."""
import sys
from sael.verification import golden_fixtures as _implementation

sys.modules[__name__] = _implementation
