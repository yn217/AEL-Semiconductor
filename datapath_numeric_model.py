"""Compatibility module. Implementation lives in sael.core.datapath_numeric_model."""
import sys
from sael.core import datapath_numeric_model as _implementation

sys.modules[__name__] = _implementation
