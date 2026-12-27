"""Compatibility module. Implementation lives in sael.core.interrupt_model."""
import sys
from sael.core import interrupt_model as _implementation

sys.modules[__name__] = _implementation
