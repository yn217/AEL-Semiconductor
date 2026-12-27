"""Compatibility module. Implementation lives in sael.review.residual_transaction."""
import sys
from sael.review import residual_transaction as _implementation

sys.modules[__name__] = _implementation
