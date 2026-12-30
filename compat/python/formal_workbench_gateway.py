"""Compatibility module. Implementation lives in sael.verification.formal_workbench_gateway."""
import sys
from sael.verification import formal_workbench_gateway as _implementation

sys.modules[__name__] = _implementation
