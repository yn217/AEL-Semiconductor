"""Compatibility module. Implementation lives in sael.source.source_identity_view."""
import sys
from sael.source import source_identity_view as _implementation

sys.modules[__name__] = _implementation
