"""Compatibility module. Implementation lives in sael.core.resolver."""
import sys
from sael.core import resolver as _implementation

sys.modules[__name__] = _implementation
