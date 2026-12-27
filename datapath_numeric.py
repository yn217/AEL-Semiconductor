"""Compatibility module. Implementation lives in sael.core.datapath_numeric."""
import sys
from sael.core import datapath_numeric as _implementation

sys.modules[__name__] = _implementation
