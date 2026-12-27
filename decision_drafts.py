"""Compatibility module. Implementation lives in sael.core.decision_drafts."""
import sys
from sael.core import decision_drafts as _implementation

sys.modules[__name__] = _implementation
