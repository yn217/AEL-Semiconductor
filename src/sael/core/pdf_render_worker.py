"""Isolated PDFium page renderer. Reads PDF bytes on stdin, writes one PNG."""
import math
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


if __name__ == '__main__':
    data = sys.stdin.buffer.read(64 * 1024**2 + 1)
    if len(data) > 64 * 1024**2:
        sys.exit(2)
    try:
        sys.stdout.buffer.write(render(data, int(sys.argv[1])))
    except Exception as error:
        print(type(error).__name__, file=sys.stderr)
        sys.exit(2)
