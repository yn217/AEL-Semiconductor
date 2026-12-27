"""Compatibility module. Implementation lives in sael.core.semiconductor_model."""
import sys
from sael.core import semiconductor_model as _implementation

sys.modules[__name__] = _implementation
