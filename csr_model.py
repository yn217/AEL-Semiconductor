"""Compatibility module. Implementation lives in sael.core.csr_model."""
import sys
from sael.core import csr_model as _implementation

sys.modules[__name__] = _implementation
