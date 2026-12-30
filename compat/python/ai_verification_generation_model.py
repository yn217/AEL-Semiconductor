"""Compatibility module. Implementation lives in sael.ai.ai_verification_generation_model."""
import sys
from sael.ai import ai_verification_generation_model as _implementation

sys.modules[__name__] = _implementation
