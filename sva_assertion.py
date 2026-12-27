"""Compatibility module. Implementation lives in sael.parsers.sva_assertion."""
import sys
from sael.parsers import sva_assertion as _implementation

sys.modules[__name__] = _implementation
