"""Compatibility module. Implementation lives in sael.core.template_ip_catalog."""
import sys
from sael.core import template_ip_catalog as _implementation

sys.modules[__name__] = _implementation
