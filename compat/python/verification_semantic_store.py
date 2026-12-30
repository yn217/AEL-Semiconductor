"""Compatibility module. Implementation lives in sael.verification.verification_semantic_store."""
import sys
from sael.verification import verification_semantic_store as _implementation

sys.modules[__name__] = _implementation
