"""Compatibility entry point for sael.analysis.elaboration."""
import sys
from sael.analysis import elaboration as _implementation

if __name__ == "__main__":
    _implementation.main()
else:
    sys.modules[__name__] = _implementation
