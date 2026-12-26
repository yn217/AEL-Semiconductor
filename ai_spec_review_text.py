"""Compatibility module. Implementation lives in sael.ai.ai_spec_review_text."""
import sys
from sael.ai import ai_spec_review_text as _implementation

sys.modules[__name__] = _implementation
