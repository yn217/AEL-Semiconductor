"""Compatibility module. Implementation lives in sael.ai.agent_orchestration."""
import sys
from sael.ai import agent_orchestration as _implementation

sys.modules[__name__] = _implementation
