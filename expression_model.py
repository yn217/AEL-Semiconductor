"""Compatibility module. Implementation lives in sael.core.expression_model."""
import sys
from sael.core import expression_model as _implementation

sys.modules[__name__] = _implementation
