"""Compatibility module. Implementation lives in sael.core.address_space."""
import sys
from sael.core import address_space as _implementation

sys.modules[__name__] = _implementation
