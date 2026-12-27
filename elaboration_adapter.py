"""Compatibility module. Implementation lives in sael.integration.elaboration_adapter."""
import sys
from sael.integration import elaboration_adapter as _implementation

sys.modules[__name__] = _implementation
