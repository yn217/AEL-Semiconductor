"""Compatibility module. Implementation lives in sael.analysis.transaction_lifecycle."""
import sys
from sael.analysis import transaction_lifecycle as _implementation

sys.modules[__name__] = _implementation
