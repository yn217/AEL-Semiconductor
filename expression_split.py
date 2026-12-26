"""Compatibility module. Implementation lives in sael.core.expression_split."""
import sys
from sael.core import expression_split as _implementation

sys.modules[__name__] = _implementation
