"""Compatibility module. Implementation lives in sael.core.multi_pane."""
import sys
from sael.core import multi_pane as _implementation

sys.modules[__name__] = _implementation
