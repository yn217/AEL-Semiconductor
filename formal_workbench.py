"""Compatibility module. Implementation lives in sael.verification.formal_workbench. """
import sys
from sael.verification import formal_workbench as _implementation

sys.modules[__name__] = _implementation
