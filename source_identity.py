"""Compatibility module. Implementation lives in sael.source.source_identity."""
import sys
from sael.source import source_identity as _implementation

sys.modules[__name__] = _implementation
