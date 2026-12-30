"""Snapshot-local, module-scoped signal suggestions from the selective SV index."""
from bisect import bisect_left
from collections import OrderedDict
import re
from threading import Lock

_catalog_lock = Lock()


def signal_page(index, module, prefix='', start=0, size=50):
    if (not isinstance(prefix, str) or not re.fullmatch(r'[A-Za-z0-9_$]{0,256}', prefix)
            or not 0 <= start <= 1_000_000 or not 1 <= size <= 100):
        raise ValueError('Invalid signal page')
    if index.parseLevel not in ('L1', 'L1-selective'):
        return dict(status='unsupported', items=[], nextStart=None)
    with _catalog_lock:
        catalogs = getattr(index, '_suggestion_catalogs', None)
        if catalogs is None:
            catalogs = index._suggestion_catalogs = OrderedDict()
        catalog = catalogs.get(module)
        if catalog is not None:
            catalogs.move_to_end(module)
    if catalog is None:
        ports, error = index.module_ports(module)
        declarations = index.module_signal_widths.get(module)
        if ports is None or declarations is None:
            return dict(status='unsupported', items=[], nextStart=None, reason=error or 'Incomplete declarations')
        rows = {}
        for name, width in declarations.items():
            rows[name] = dict(name=name, direction=None, width=width)
        for name, port in ports.items():
            bounds = port.get('widthRange')
            constant = not bounds or all(re.fullmatch(r'[+-]?\d{1,12}', str(v).strip()) for v in bounds)
            width = port.get('width') if constant and not port.get('scalarCheckUnsupported') else None
            rows[name] = dict(name=name, direction=port.get('direction'), width=width)
        catalog = sorted(rows.values(), key=lambda row: row['name'])
        # Bound retained suggestions across hierarchy navigation. Large modules
        # remain pageable without evicting the entire working set.
        if len(catalog) <= 100_000:
            with _catalog_lock:
                catalogs.pop(module, None)
                while catalogs and (len(catalogs) >= 8 or sum(map(len, catalogs.values())) + len(catalog) > 100_000):
                    catalogs.popitem(last=False)
                catalogs[module] = catalog
    first = bisect_left(catalog, prefix, key=lambda row: row['name'])
    end = bisect_left(catalog, prefix + chr(0x10ffff), key=lambda row: row['name'])
    pos = min(first + start, end)
    stop = min(pos + size, end)
    return dict(status='available', items=catalog[pos:stop], nextStart=stop-first if stop < end else None)
