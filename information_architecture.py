"""Compatibility module. Implementation lives in sael.core.information_architecture."""
import sys
from sael.core import information_architecture as _implementation

sys.modules[__name__] = _implementation
