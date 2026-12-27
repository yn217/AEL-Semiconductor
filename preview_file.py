"""Compatibility module. Implementation lives in sael.source.preview_file."""
import sys
from sael.source import preview_file as _implementation

sys.modules[__name__] = _implementation
