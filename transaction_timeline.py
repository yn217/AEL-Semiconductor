"""Compatibility module. Implementation lives in sael.analysis.transaction_timeline."""
import sys
from sael.analysis import transaction_timeline as _implementation

sys.modules[__name__] = _implementation
