"""Compatibility module. Implementation lives in sael.ai.ai_quality_eval."""
import sys
from sael.ai import ai_quality_eval as _implementation

sys.modules[__name__] = _implementation
