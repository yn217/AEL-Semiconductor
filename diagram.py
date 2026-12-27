"""Compatibility module. Implementation lives in sael.source.diagram."""
import sys
from sael.source import diagram as _implementation

sys.modules[__name__] = _implementation
