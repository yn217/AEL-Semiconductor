"""Compatibility module. Implementation lives in sael.analysis.fsm_view_model."""
import sys
from sael.analysis import fsm_view_model as _implementation

sys.modules[__name__] = _implementation
