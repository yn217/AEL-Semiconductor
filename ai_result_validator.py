"""Compatibility module. Implementation lives in sael.ai.ai_result_validator."""
import sys
from sael.ai import ai_result_validator as _implementation

sys.modules[__name__] = _implementation
