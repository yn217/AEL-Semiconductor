"""Compatibility module. Implementation lives in sael.verification.golden_dataset."""
import sys
from sael.verification import golden_dataset as _implementation

sys.modules[__name__] = _implementation
