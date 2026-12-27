"""Compatibility module. Implementation lives in sael.core.context_staleness."""
import sys
from sael.core import context_staleness as _implementation

sys.modules[__name__] = _implementation
