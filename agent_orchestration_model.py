"""Compatibility module. Implementation lives in sael.ai.agent_orchestration_model."""
import sys
from sael.ai import agent_orchestration_model as _implementation

sys.modules[__name__] = _implementation
