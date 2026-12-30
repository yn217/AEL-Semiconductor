"""Compatibility module. Implementation lives in sael.core.soc_consistency."""
import sys
from sael.core import soc_consistency as _implementation

sys.modules[__name__] = _implementation
