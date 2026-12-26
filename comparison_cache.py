"""Compatibility module. Implementation lives in sael.core.comparison_cache."""
import sys
from sael.core import comparison_cache as _implementation

sys.modules[__name__] = _implementation
