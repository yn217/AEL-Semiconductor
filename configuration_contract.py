"""Compatibility module. Implementation lives in sael.core.configuration_contract."""
import sys
from sael.core import configuration_contract as _implementation

sys.modules[__name__] = _implementation
