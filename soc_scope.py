"""Compatibility module. Implementation lives in sael.core.soc_scope."""
import sys
from sael.core import soc_scope as _implementation

sys.modules[__name__] = _implementation
