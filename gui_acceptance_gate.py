"""Compatibility module. Implementation lives in sael.core.gui_acceptance_gate."""
import sys
from sael.core import gui_acceptance_gate as _implementation

sys.modules[__name__] = _implementation
