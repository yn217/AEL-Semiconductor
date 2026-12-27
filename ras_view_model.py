"""Compatibility module. Implementation lives in sael.core.ras_view_model."""
import sys
from sael.core import ras_view_model as _implementation

sys.modules[__name__] = _implementation
