"""Compatibility module. Implementation lives in sael.source.model_loader."""
import sys
from sael.source import model_loader as _implementation

sys.modules[__name__] = _implementation
