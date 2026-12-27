"""Compatibility module. Implementation lives in sael.ai.ai_session_exchange."""
import sys
from sael.ai import ai_session_exchange as _implementation

sys.modules[__name__] = _implementation
