"""Compatibility module. Implementation lives in sael.ai.ai_review_view."""
import sys
from sael.ai import ai_review_view as _implementation

sys.modules[__name__] = _implementation
