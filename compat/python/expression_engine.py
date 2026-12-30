"""Compatibility module. Implementation lives in sael.core.expression_engine."""
import sys
from sael.core import expression_engine as _implementation

sys.modules[__name__] = _implementation
