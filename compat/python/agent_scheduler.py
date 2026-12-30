"""Compatibility module. Implementation lives in sael.ai.agent_scheduler."""
import sys
from sael.ai import agent_scheduler as _implementation

sys.modules[__name__] = _implementation
