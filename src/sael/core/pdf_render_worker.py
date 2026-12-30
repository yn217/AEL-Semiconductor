"""Isolated PDFium page renderer. Reads PDF bytes on stdin, writes one PNG."""
import math
import json
import ctypes
import struct
import sys
import zlib


def chunk(kind, data):
    return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data) & 0xffffffff)


def render(data, page_number):
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(data)
    try:
        if not 1 <= page_number <= len(doc):
            raise ValueError('page out of range')
        page = doc[page_number - 1]
        try:
            w, h = page.get_size()
            if not all(math.isfinite(v) and v > 0 for v in (w, h)):
                raise ValueError('invalid page size')
            scale = min(2.0, 1400 / w, 1800 / h, math.sqrt(2_500_000 / (w * h)))
            bitmap = page.render(scale=scale, force_bitmap_format=pdfium.raw.FPDFBitmap_BGR,
                                 rev_byteorder=True, may_draw_forms=False, draw_annots=True, limit_image_cache=True)
            try:
                width, height, stride = bitmap.width, bitmap.height, bitmap.stride
                if width * height > 2_510_000 or bitmap.mode != 'RGB':
                    raise ValueError('invalid bitmap')
                raw = bytes(bitmap.buffer)
                compressor = zlib.compressobj(3)
                parts = []
                for y in range(height):
                    parts.append(compressor.compress(b'\0' + raw[y * stride:y * stride + width * 3]))
                parts.append(compressor.flush())
                return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0))
                        + chunk(b'IDAT', b''.join(parts)) + chunk(b'IEND', b''))
            finally:
                bitmap.close()
        finally:
            page.close()
    finally:
        doc.close()


def geometry(data, page_number):
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(data)
    try:
        if not 1 <= page_number <= len(doc):
            raise ValueError('page out of range')
        page = doc[page_number - 1]
        try:
            return dict(pageBox=list(page.get_bbox()), rotation=page.get_rotation())
        finally:
            page.close()
    finally:
        doc.close()


def locate(data, page_number, needle):
    """Locate a unique whitespace-normalized text run in the PDF text layer."""
    import pypdfium2 as pdfium
    needle = ' '.join(needle.split())
    if not 3 <= len(needle) <= 512:
        return dict(status='unsupported', boxes=[])
    doc = pdfium.PdfDocument(data)
    try:
        if not 1 <= page_number <= len(doc):
            return dict(status='not_found', boxes=[])
        page = doc[page_number - 1]
        try:
            text = page.get_textpage()
            try:
                count = text.count_chars()
                if count > 100000:
                    return dict(status='unsupported', boxes=[])
                chars, indices = [], []
                for i in range(count):
                    code = pdfium.raw.FPDFText_GetUnicode(text, i)
                    if not code or code > 0x10ffff or 0xd800 <= code <= 0xdfff:
                        continue
                    char = chr(code)
                    if char.isspace():
                        if not chars or chars[-1] == ' ':
                            continue
                        char = ' '
                    chars.append(char); indices.append(i)
                haystack = ''.join(chars)
                start = haystack.find(needle)
                if start < 0:
                    return dict(status='not_found', boxes=[])
                if haystack.find(needle, start + 1) >= 0:
                    return dict(status='ambiguous', boxes=[])
                boxes = []
                vertical = page.get_rotation() % 180 != 0
                for char, index in zip(needle, indices[start:start + len(needle)]):
                    try:
                        l, b, r, t = text.get_charbox(index)
                    except Exception:
                        if not char.isspace():
                            return dict(status='unsupported', boxes=[])
                        continue
                    if r <= l or t <= b:
                        continue
                    points = []
                    for x, y in ((l, b), (l, t), (r, b), (r, t)):
                        px, py = ctypes.c_int(), ctypes.c_int()
                        if not pdfium.raw.FPDF_PageToDevice(page, 0, 0, 10000, 10000, 0, x, y, px, py):
                            return dict(status='unsupported', boxes=[])
                        points.append((px.value / 10000, py.value / 10000))
                    box = [max(0, min(p[0] for p in points)), max(0, min(p[1] for p in points)),
                           min(1, max(p[0] for p in points)), min(1, max(p[1] for p in points))]
                    if box[0] >= box[2] or box[1] >= box[3]:
                        continue
                    axis, along = (0, 1) if vertical else (1, 0)
                    same_line = False
                    if boxes:
                        prior = boxes[-1]
                        overlap = min(prior[axis + 2], box[axis + 2]) - max(prior[axis], box[axis])
                        thickness = min(prior[axis + 2] - prior[axis], box[axis + 2] - box[axis])
                        gap = max(0, box[along] - prior[along + 2], prior[along] - box[along + 2])
                        same_line = overlap >= .6 * thickness and gap <= 2 * thickness
                    if same_line:
                        prior = boxes[-1]
                        prior[:] = [min(prior[0], box[0]), min(prior[1], box[1]),
                                    max(prior[2], box[2]), max(prior[3], box[3])]
                    else:
                        boxes.append(box)
                    if len(boxes) > 32:
                        return dict(status='unsupported', boxes=[])
                return dict(status='matched' if boxes else 'unsupported', boxes=boxes)
            finally:
                text.close()
        finally:
            page.close()
    finally:
        doc.close()


if __name__ == '__main__':
    try:
        if len(sys.argv) > 2 and sys.argv[2] == '--locate':
            length = struct.unpack('>I', sys.stdin.buffer.read(4))[0]
            if length > 2048:
                sys.exit(2)
            needle = sys.stdin.buffer.read(length).decode('utf8')
            data = sys.stdin.buffer.read(64 * 1024**2 + 1)
            if len(data) > 64 * 1024**2:
                sys.exit(2)
            sys.stdout.write(json.dumps(locate(data, int(sys.argv[1]), needle)))
        elif len(sys.argv) > 2 and sys.argv[2] == '--geometry':
            data = sys.stdin.buffer.read(64 * 1024**2 + 1)
            if len(data) > 64 * 1024**2:
                sys.exit(2)
            page_number = int(sys.argv[1])
            meta = json.dumps(geometry(data, page_number)).encode('utf8')
            sys.stdout.buffer.write(struct.pack('>I', len(meta)) + meta + render(data, page_number))
        else:
            data = sys.stdin.buffer.read(64 * 1024**2 + 1)
            if len(data) > 64 * 1024**2:
                sys.exit(2)
            sys.stdout.buffer.write(render(data, int(sys.argv[1])))
    except Exception as error:
        print(type(error).__name__, file=sys.stderr)
        sys.exit(2)
