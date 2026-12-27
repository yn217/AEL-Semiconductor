"""Compatibility module. Implementation lives in sael.core.address_space_view."""
import sys
from sael.core import address_space_view as _implementation

sys.modules[__name__] = _implementation
