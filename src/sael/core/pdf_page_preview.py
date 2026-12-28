"""Bounded, isolated rendering of a verified original PDF page."""
from collections import OrderedDict
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys
import threading

_slots = threading.BoundedSemaphore(2)
_lock = threading.Lock()
_cache = OrderedDict()
_bytes = 0
_budget = 24 * 1024**2


def locate_page_text(data, page, needle):
    """Find a unique text-layer match in an isolated renderer process."""
    encoded = needle.encode('utf8') if isinstance(needle, str) else b''
    if (not isinstance(needle, str) or type(page) is not int or not 1 <= page <= 10000 or len(data) > 64 * 1024**2
            or not 3 <= len(needle) <= 512 or len(encoded) > 2048):
        return dict(status='unsupported', boxes=[])
    if not _slots.acquire(blocking=False):
        raise RuntimeError('PDF rendering is busy')
    try:
        worker = Path(__file__).with_name('pdf_render_worker.py')
        try:
            proc = subprocess.run([sys.executable, str(worker), str(page), '--locate'],
                                  input=struct.pack('>I', len(encoded)) + encoded + data,
                                  capture_output=True, timeout=20, check=False)
        except subprocess.TimeoutExpired:
            return dict(status='unsupported', boxes=[])
        if proc.returncode or len(proc.stdout) > 8192:
            return dict(status='unsupported', boxes=[])
        try:
            result = json.loads(proc.stdout)
        except (ValueError, UnicodeError):
            return dict(status='unsupported', boxes=[])
        return result
    finally:
        _slots.release()


def render_page(data, page):
    global _bytes
    if type(page) is not int or not 1 <= page <= 10000 or len(data) > 64 * 1024**2:
        raise ValueError('invalid PDF page')
    key = (hashlib.sha256(data).digest(), page)
    with _lock:
        if key in _cache:
            _cache.move_to_end(key)
            return _cache[key]
    if not _slots.acquire(blocking=False):
        raise RuntimeError('PDF rendering is busy')
    try:
        worker = Path(__file__).with_name('pdf_render_worker.py')
        try:
            proc = subprocess.run([sys.executable, str(worker), str(page)], input=data,
                                  capture_output=True, timeout=20, check=False)
        except subprocess.TimeoutExpired as error:
            raise ValueError('PDF rendering timed out') from error
        if proc.returncode or not proc.stdout.startswith(b'\x89PNG\r\n\x1a\n'):
            raise ValueError('PDF page could not be rendered')
        image = proc.stdout
    finally:
        _slots.release()
    if len(image) <= _budget:
        with _lock:
            old = _cache.pop(key, None)
            if old is not None:
                _bytes -= len(old)
            while _cache and (_bytes + len(image) > _budget or len(_cache) >= 32):
                _, old = _cache.popitem(last=False)
                _bytes -= len(old)
            _cache[key] = image
            _bytes += len(image)
    return image
