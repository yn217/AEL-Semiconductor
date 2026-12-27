"""Compatibility module. Implementation lives in sael.core.gui_migration_ledger."""
import sys
from sael.core import gui_migration_ledger as _implementation

sys.modules[__name__] = _implementation
