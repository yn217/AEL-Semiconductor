"""Compatibility module. Implementation lives in sael.ai.task_dispatch_budget."""
import sys
from sael.ai import task_dispatch_budget as _implementation

sys.modules[__name__] = _implementation
