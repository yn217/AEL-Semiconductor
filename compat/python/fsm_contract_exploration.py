"""Compatibility module. Implementation lives in sael.analysis.fsm_contract_exploration."""
import sys
from sael.analysis import fsm_contract_exploration as _implementation

sys.modules[__name__] = _implementation
