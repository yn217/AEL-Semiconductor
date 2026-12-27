"""Compatibility module. Implementation lives in sael.integration.eda_adapter."""
import sys
from sael.integration import eda_adapter as _implementation

sys.modules[__name__] = _implementation
