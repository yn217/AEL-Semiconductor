"""Compatibility module. Implementation lives in sael.ai.ai_policy_gate."""
import sys
from sael.ai import ai_policy_gate as _implementation

sys.modules[__name__] = _implementation
