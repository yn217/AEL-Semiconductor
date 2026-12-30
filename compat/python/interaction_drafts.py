"""Compatibility module. Implementation lives in sael.combination.interaction_drafts."""
import sys
from sael.combination import interaction_drafts as _implementation

sys.modules[__name__] = _implementation
