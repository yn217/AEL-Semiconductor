"""Compatibility module. Implementation lives in sael.core.coherency_contract."""
import sys
from sael.core import coherency_contract as _implementation

sys.modules[__name__] = _implementation
