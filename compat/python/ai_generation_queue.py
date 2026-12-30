"""Compatibility module. Implementation lives in sael.ai.ai_generation_queue."""
import sys
from sael.ai import ai_generation_queue as _implementation

sys.modules[__name__] = _implementation
