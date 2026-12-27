"""Compatibility module. Implementation lives in sael.core.arbitration_contract."""
import sys
from sael.core import arbitration_contract as _implementation

sys.modules[__name__] = _implementation
