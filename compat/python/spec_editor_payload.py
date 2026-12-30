"""Compatibility module. Implementation lives in sael.source.spec_editor_payload."""
import sys
from sael.source import spec_editor_payload as _implementation

sys.modules[__name__] = _implementation
