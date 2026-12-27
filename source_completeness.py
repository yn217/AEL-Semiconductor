"""Compatibility module. Implementation lives in sael.source.source_completeness."""
import sys
from sael.source import source_completeness as _implementation

sys.modules[__name__] = _implementation
