"""Compatibility module. Implementation lives in sael.core.eda_capability."""
import sys
from sael.core import eda_capability as _implementation

sys.modules[__name__] = _implementation
