"""Compatibility module. Implementation lives in sael.verification.pattern_editor_model."""
import sys
from sael.verification import pattern_editor_model as _implementation

sys.modules[__name__] = _implementation
