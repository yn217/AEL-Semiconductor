"""Compatibility module. Implementation lives in sael.ai.ai_provider_adapter."""
import sys
from sael.ai import ai_provider_adapter as _implementation

sys.modules[__name__] = _implementation
