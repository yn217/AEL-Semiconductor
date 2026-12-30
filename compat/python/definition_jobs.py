"""Compatibility module. Implementation lives in sael.ai.definition_jobs."""
import sys
from sael.ai import definition_jobs as _implementation

sys.modules[__name__] = _implementation
