"""Compatibility module. Implementation lives in sael.core.evaluation_window."""
import sys
from sael.core import evaluation_window as _implementation

sys.modules[__name__] = _implementation
