"""Compatibility module. Implementation lives in sael.core.token_budget."""
import sys
from sael.core import token_budget as _implementation

sys.modules[__name__] = _implementation
