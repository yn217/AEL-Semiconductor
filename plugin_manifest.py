"""Compatibility module. Implementation lives in sael.core.plugin_manifest."""
import sys
from sael.core import plugin_manifest as _implementation

sys.modules[__name__] = _implementation
