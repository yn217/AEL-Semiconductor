"""Compatibility module. Implementation lives in sael.ai.retry_workbench."""
import sys
from sael.ai import retry_workbench as _implementation

sys.modules[__name__] = _implementation
