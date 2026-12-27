"""Compatibility module. Implementation lives in sael.integration.security_confidentiality."""
import sys
from sael.integration import security_confidentiality as _implementation

sys.modules[__name__] = _implementation
