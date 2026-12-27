"""Compatibility module. Implementation lives in sael.core.memory_contract."""
import sys
from sael.core import memory_contract as _implementation

sys.modules[__name__] = _implementation
