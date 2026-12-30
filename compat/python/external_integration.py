"""Compatibility module. Implementation lives in sael.integration.external_integration."""
import sys
from sael.integration import external_integration as _implementation

sys.modules[__name__] = _implementation
