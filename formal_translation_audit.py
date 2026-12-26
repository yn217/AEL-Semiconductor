"""Compatibility module. Implementation lives in sael.verification.formal_translation_audit."""
import sys
from sael.verification import formal_translation_audit as _implementation

sys.modules[__name__] = _implementation
