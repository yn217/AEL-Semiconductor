"""Compatibility module. Implementation lives in sael.core.decision_catalog."""
import sys
from sael.core import decision_catalog as _implementation

sys.modules[__name__] = _implementation
