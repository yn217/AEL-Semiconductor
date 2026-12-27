"""Compatibility module. Implementation lives in sael.ai.manual_submission_receipt."""
import sys
from sael.ai import manual_submission_receipt as _implementation

sys.modules[__name__] = _implementation
