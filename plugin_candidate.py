"""Compatibility module. Implementation lives in sael.core.plugin_candidate."""
import sys
from sael.core import plugin_candidate as _implementation

sys.modules[__name__] = _implementation
