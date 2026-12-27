"""Compatibility module. Implementation lives in sael.ai.ai_candidate_quality."""
import sys
from sael.ai import ai_candidate_quality as _implementation

sys.modules[__name__] = _implementation
