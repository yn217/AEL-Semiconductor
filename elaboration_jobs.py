"""Compatibility module. Implementation lives in sael.ai.elaboration_jobs."""
import sys
from sael.ai import elaboration_jobs as _implementation

sys.modules[__name__] = _implementation
