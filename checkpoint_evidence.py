"""Compatibility module. Implementation lives in sael.verification.checkpoint_evidence."""
import sys
from sael.verification import checkpoint_evidence as _implementation

sys.modules[__name__] = _implementation
