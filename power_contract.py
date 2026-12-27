"""Compatibility module. Implementation lives in sael.core.power_contract."""
import sys
from sael.core import power_contract as _implementation

sys.modules[__name__] = _implementation
