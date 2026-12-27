"""Compatibility module. Implementation lives in sael.core.numeric_contract."""
import sys
from sael.core import numeric_contract as _implementation

sys.modules[__name__] = _implementation
