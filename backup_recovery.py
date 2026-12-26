"""Compatibility module. Implementation lives in sael.storage.backup_recovery."""
import sys
from sael.storage import backup_recovery as _implementation

sys.modules[__name__] = _implementation
