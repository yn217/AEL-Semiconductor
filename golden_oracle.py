"""Compatibility module. Implementation lives in sael.verification.golden_oracle."""
import sys
from sael.verification import golden_oracle as _implementation

sys.modules[__name__] = _implementation
