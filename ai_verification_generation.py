"""Compatibility module. Implementation lives in sael.ai.ai_verification_generation."""
import sys
from sael.ai import ai_verification_generation as _implementation

sys.modules[__name__] = _implementation
