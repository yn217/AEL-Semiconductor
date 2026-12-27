"""Compatibility module. Implementation lives in sael.ai.ai_qa_thread."""
import sys
from sael.ai import ai_qa_thread as _implementation

sys.modules[__name__] = _implementation
