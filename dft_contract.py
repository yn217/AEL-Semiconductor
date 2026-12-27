"""Compatibility module. Implementation lives in sael.core.dft_contract."""
import sys
from sael.core import dft_contract as _implementation

sys.modules[__name__] = _implementation
