"""Compatibility module. Implementation lives in sael.integration.plugin_host."""
import sys
from sael.integration import plugin_host as _implementation

sys.modules[__name__] = _implementation
