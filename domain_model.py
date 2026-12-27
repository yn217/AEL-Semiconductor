"""Compatibility module. Implementation lives in sael.core.domain_model."""
import sys
from sael.core import domain_model as _implementation

sys.modules[__name__] = _implementation
