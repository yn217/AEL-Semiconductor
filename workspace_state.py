"""Compatibility module. Implementation lives in sael.core.workspace_state."""
import sys
from sael.core import workspace_state as _implementation

sys.modules[__name__] = _implementation
