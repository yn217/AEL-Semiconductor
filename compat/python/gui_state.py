"""Compatibility module. Implementation lives in sael.core.gui_state."""
import sys
from sael.core import gui_state as _implementation

sys.modules[__name__] = _implementation
