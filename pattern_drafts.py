"""Compatibility module. Implementation lives in sael.verification.pattern_drafts."""
import sys
from sael.verification import pattern_drafts as _implementation

sys.modules[__name__] = _implementation
