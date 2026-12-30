"""Compatibility module. Implementation lives in sael.core.fsm_contract."""
import sys
from sael.core import fsm_contract as _implementation

sys.modules[__name__] = _implementation
