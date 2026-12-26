"""Compatibility module. Implementation lives in sael.ai.ai_judgment_freshness."""
import sys
from sael.ai import ai_judgment_freshness as _implementation

sys.modules[__name__] = _implementation
