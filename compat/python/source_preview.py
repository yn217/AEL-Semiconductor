"""Compatibility module. Implementation lives in sael.source.source_preview."""
import sys
from sael.source import source_preview as _implementation

sys.modules[__name__] = _implementation
