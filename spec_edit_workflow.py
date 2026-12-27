"""Compatibility module. Implementation lives in sael.source.spec_edit_workflow."""
import sys
from sael.source import spec_edit_workflow as _implementation

sys.modules[__name__] = _implementation
