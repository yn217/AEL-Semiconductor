"""Compatibility module. Implementation lives in sael.source.artifact_refresh."""
import sys
from sael.source import artifact_refresh as _implementation

sys.modules[__name__] = _implementation
