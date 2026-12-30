"""Compatibility module. Implementation lives in sael.core.visual_cognition."""
import sys
from sael.core import visual_cognition as _implementation

sys.modules[__name__] = _implementation
