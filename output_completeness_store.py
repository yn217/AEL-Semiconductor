"""Compatibility module. Implementation lives in sael.ai.output_completeness_store."""
import sys
from sael.ai import output_completeness_store as _implementation

sys.modules[__name__] = _implementation
