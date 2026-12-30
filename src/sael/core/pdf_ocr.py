"""Explicit local OCR of one PDF page. Results are review-only drafts."""
import argparse
import csv
import hashlib
import io
import json
import math
import re
import shutil
import struct
import subprocess
import threading
from pathlib import Path

from sael.core.pdf_page_preview import render_page

MAX_PDF = 64 * 1024**2
_slots = threading.BoundedSemaphore(2)


def parse_words(tsv, width, height):
    if width <= 0 or height <= 0:
        raise ValueError('Invalid image size')
    words = []
    for row in csv.DictReader(io.StringIO(tsv), delimiter='\t'):
        if row.get('level') != '5' or not (row.get('text') or '').strip():
            continue
        try:
            x, y, w, h = (int(row[k]) for k in ('left', 'top', 'width', 'height'))
            confidence = float(row['conf'])
        except (KeyError, TypeError, ValueError):
            continue
        if (not math.isfinite(confidence) or not 0 <= confidence <= 100 or min(x, y) < 0
                or min(w, h) <= 0 or x + w > width or y + h > height):
            continue
        words.append(dict(text=row['text'], confidence=confidence,
                          bbox=[x / width, y / height, (x + w) / width, (y + h) / height]))
        if len(words) >= 20000:
            raise ValueError('OCR word limit exceeded')
    return words


def recognize(data, page, language='eng'):
    if not _slots.acquire(blocking=False):
        raise RuntimeError('Local OCR is busy')
    try:
        return _recognize(data, page, language)
    finally:
        _slots.release()


def _recognize(data, page, language):
    if len(data) > MAX_PDF or not re.fullmatch(r'[a-zA-Z0-9_]+(?:\+[a-zA-Z0-9_]+)*', language):
        raise ValueError('Invalid PDF size or OCR language')
    executable = shutil.which('tesseract')
    if not executable:
        raise RuntimeError('Local Tesseract installation required')
    png = render_page(data, page)
    width, height = struct.unpack('>II', png[16:24])
    try:
        proc = subprocess.run([executable, 'stdin', 'stdout', '-l', language, 'tsv'],
                              input=png, capture_output=True, timeout=30, check=False)
    except subprocess.TimeoutExpired as error:
        raise ValueError('OCR timed out') from error
    if proc.returncode or len(proc.stdout) > 8 * 1024**2:
        raise ValueError('Local OCR failed or exceeded output limit')
    words = parse_words(proc.stdout.decode('utf8'), width, height)
    return dict(sourceHash=hashlib.sha256(data).hexdigest(), page=page, origin='local_ocr',
                reviewState='needs_review', coordinateSystem='rendered_page_top_left_normalized',
                language=language, words=words)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('pdf', type=Path)
    parser.add_argument('--page', type=int, required=True)
    parser.add_argument('--language', default='eng')
    args = parser.parse_args()
    with args.pdf.open('rb') as stream:
        data = stream.read(MAX_PDF + 1)
    print(json.dumps(recognize(data, args.page, args.language), ensure_ascii=True))


if __name__ == '__main__':
    main()
