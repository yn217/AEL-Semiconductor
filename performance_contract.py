"""Compatibility module. Implementation lives in sael.core.performance_contract."""
import sys
from sael.core import performance_contract as _implementation

sys.modules[__name__] = _implementation
