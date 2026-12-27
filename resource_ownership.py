"""Compatibility module. Implementation lives in sael.core.resource_ownership."""
import sys
from sael.core import resource_ownership as _implementation

sys.modules[__name__] = _implementation
