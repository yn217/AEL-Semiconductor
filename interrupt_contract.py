"""Compatibility module. Implementation lives in sael.core.interrupt_contract."""
import sys
from sael.core import interrupt_contract as _implementation

sys.modules[__name__] = _implementation
