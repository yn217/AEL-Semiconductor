"""Compatibility module. Implementation lives in sael.source.source_archive."""
import sys
from sael.source import source_archive as _implementation

sys.modules[__name__] = _implementation
