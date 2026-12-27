"""Compatibility module. Implementation lives in sael.core.workflow_transitions."""
import sys
from sael.core import workflow_transitions as _implementation

sys.modules[__name__] = _implementation
