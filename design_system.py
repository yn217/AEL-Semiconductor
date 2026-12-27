"""Compatibility module. Implementation lives in sael.core.design_system."""
import sys
from sael.core import design_system as _implementation

sys.modules[__name__] = _implementation
