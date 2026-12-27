"""Compatibility module. Implementation lives in sael.core.workflow_progress."""
import sys
from sael.core import workflow_progress as _implementation

sys.modules[__name__] = _implementation
