"""Compatibility module. Implementation lives in sael.core.semiconductor_ir."""
import sys
from sael.core import semiconductor_ir as _implementation

sys.modules[__name__] = _implementation
