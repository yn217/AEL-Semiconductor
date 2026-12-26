"""Compatibility module. Implementation lives in sael.core.expr_eval."""
import sys
from sael.core import expr_eval as _implementation

sys.modules[__name__] = _implementation
