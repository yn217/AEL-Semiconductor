"""Compatibility module. Implementation lives in sael.ai.task_router."""
import sys
from sael.ai import task_router as _implementation

sys.modules[__name__] = _implementation
