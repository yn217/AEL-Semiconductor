"""Compatibility module. Implementation lives in sael.source.readonly_scope_cache."""
import sys
from sael.source import readonly_scope_cache as _implementation

sys.modules[__name__] = _implementation
