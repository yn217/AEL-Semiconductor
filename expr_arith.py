"""Compatibility module. Implementation lives in sael.core.expr_arith."""
import sys
from sael.core import expr_arith as _implementation

sys.modules[__name__] = _implementation
