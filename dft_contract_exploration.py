"""Compatibility module. Implementation lives in sael.analysis.dft_contract_exploration."""
import sys
from sael.analysis import dft_contract_exploration as _implementation

sys.modules[__name__] = _implementation
