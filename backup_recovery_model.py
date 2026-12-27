"""Compatibility module. Implementation lives in sael.core.backup_recovery_model."""
import sys
from sael.core import backup_recovery_model as _implementation

sys.modules[__name__] = _implementation
