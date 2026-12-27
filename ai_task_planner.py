"""Compatibility module. Implementation lives in sael.ai.ai_task_planner."""
import sys
from sael.ai import ai_task_planner as _implementation

sys.modules[__name__] = _implementation
