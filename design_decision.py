"""Compatibility module. Implementation lives in sael.core.design_decision."""
import sys
from sael.core import design_decision as _implementation

sys.modules[__name__] = _implementation
