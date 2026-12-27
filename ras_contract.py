"""Compatibility module. Implementation lives in sael.core.ras_contract."""
import sys
from sael.core import ras_contract as _implementation

sys.modules[__name__] = _implementation
