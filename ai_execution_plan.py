"""Compatibility module. Implementation lives in sael.ai.ai_execution_plan."""
import sys
from sael.ai import ai_execution_plan as _implementation

sys.modules[__name__] = _implementation
