"""Compatibility module. Implementation lives in sael.parsers.sv_lex_context."""
import sys
from sael.parsers import sv_lex_context as _implementation

sys.modules[__name__] = _implementation
