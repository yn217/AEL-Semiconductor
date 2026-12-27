"""Compatibility module. Implementation lives in sael.core.multi_pane_model."""
import sys
from sael.core import multi_pane_model as _implementation

sys.modules[__name__] = _implementation
