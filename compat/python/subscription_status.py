"""Compatibility module. Implementation lives in sael.core.subscription_status."""
import sys
from sael.core import subscription_status as _implementation

sys.modules[__name__] = _implementation
