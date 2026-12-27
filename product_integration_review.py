"""Compatibility module. Implementation lives in sael.core.product_integration_review."""
import sys
from sael.core import product_integration_review as _implementation

sys.modules[__name__] = _implementation
