"""Compatibility module. Implementation lives in sael.source.source_coverage_map."""
import sys
from sael.source import source_coverage_map as _implementation

sys.modules[__name__] = _implementation
