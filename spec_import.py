"""Compatibility module. Implementation lives in sael.source.spec_import."""
import sys
from sael.source import spec_import as _implementation

sys.modules[__name__] = _implementation
