"""Compatibility module. Implementation lives in sael.analysis.interface_contract_exploration."""
import sys
from sael.analysis import interface_contract_exploration as _implementation

sys.modules[__name__] = _implementation
