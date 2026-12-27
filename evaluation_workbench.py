"""Compatibility module. Implementation lives in sael.core.evaluation_workbench."""
import sys
from sael.core import evaluation_workbench as _implementation

sys.modules[__name__] = _implementation
