"""Compatibility module. Implementation lives in sael.verification.ip_oracle_runner."""
import sys
from sael.verification import ip_oracle_runner as _implementation

sys.modules[__name__] = _implementation
