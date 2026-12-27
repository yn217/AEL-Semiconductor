"""Compatibility module. Implementation lives in sael.analysis.change_scope."""
import sys
from sael.analysis import change_scope as _implementation

sys.modules[__name__] = _implementation
