"""Compatibility module. Implementation lives in sael.core.ip_perspective_packs."""
import sys
from sael.core import ip_perspective_packs as _implementation

sys.modules[__name__] = _implementation
