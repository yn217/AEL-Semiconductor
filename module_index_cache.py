"""Compatibility module. Implementation lives in sael.core.module_index_cache."""
import sys
from sael.core import module_index_cache as _implementation

sys.modules[__name__] = _implementation
