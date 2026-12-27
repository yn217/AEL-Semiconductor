"""Compatibility module. Implementation lives in sael.combination.partition_drafts."""
import sys
from sael.combination import partition_drafts as _implementation

sys.modules[__name__] = _implementation
