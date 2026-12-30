"""Compatibility module. Implementation lives in sael.core.product_integration."""
import sys
from sael.core import product_integration as _implementation

sys.modules[__name__] = _implementation
