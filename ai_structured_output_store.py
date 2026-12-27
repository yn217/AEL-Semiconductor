"""Compatibility module. Implementation lives in sael.ai.ai_structured_output_store."""
import sys
from sael.ai import ai_structured_output_store as _implementation

sys.modules[__name__] = _implementation
