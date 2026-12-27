"""Compatibility module. Implementation lives in sael.source.spec_editor_session."""
import sys
from sael.source import spec_editor_session as _implementation

sys.modules[__name__] = _implementation
