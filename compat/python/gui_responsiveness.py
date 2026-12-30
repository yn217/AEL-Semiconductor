"""Compatibility module. Implementation lives in sael.core.gui_responsiveness."""
import sys
from sael.core import gui_responsiveness as _implementation

sys.modules[__name__] = _implementation
