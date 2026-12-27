"""Compatibility module. Implementation lives in sael.parsers.hierarchy."""
import sys
from sael.parsers import hierarchy as _implementation

sys.modules[__name__] = _implementation
