"""Compatibility module. Implementation lives in sael.ai.requeue_scheduler."""
import sys
from sael.ai import requeue_scheduler as _implementation

sys.modules[__name__] = _implementation
