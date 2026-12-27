"""Compatibility module. Implementation lives in sael.analysis.transaction_ordering."""
import sys
from sael.analysis import transaction_ordering as _implementation

sys.modules[__name__] = _implementation
