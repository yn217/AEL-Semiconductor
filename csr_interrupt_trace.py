"""Compatibility module. Implementation lives in sael.core.csr_interrupt_trace."""
import sys
from sael.core import csr_interrupt_trace as _implementation

sys.modules[__name__] = _implementation
