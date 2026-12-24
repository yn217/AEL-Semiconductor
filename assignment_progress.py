"""Compact progress for densely numbered assignments within a fixed plan."""

import base64
import binascii
import zlib


class AssignmentProgress:
    def __init__(self, size, completed=()):
        if type(size) is not int or size < 0:
            raise ValueError("invalid assignment count")
        self.size = size
        self._bits = bytearray((size + 7) // 8)
        self._count = 0
        self.update(completed)

    def __contains__(self, index):
        return (type(index) is int and 0 <= index < self.size
                and bool(self._bits[index >> 3] & (1 << (index & 7))))

    def __len__(self):
        return self._count

    def __iter__(self):
        for offset, byte in enumerate(self._bits):
            while byte:
                bit = byte & -byte
                yield offset * 8 + bit.bit_length() - 1
                byte ^= bit

    def update(self, indices):
        for index in indices:
            if type(index) is not int or not 0 <= index < self.size:
                raise ValueError("assignment index outside plan")
            offset, mask = index >> 3, 1 << (index & 7)
            if not self._bits[offset] & mask:
                self._bits[offset] |= mask
                self._count += 1

    def add(self, index):
        self.update((index,))

    def copy(self):
        result = AssignmentProgress(self.size)
        result._bits = self._bits.copy()
        result._count = self._count
        return result

    def checkpoint(self):
        return {"encoding": "bitmap-zlib-v1", "bits": base64.b64encode(
            zlib.compress(self._bits)).decode("ascii")}

    @classmethod
    def restore(cls, size, value):
        if isinstance(value, list):  # checkpoints written before bitmap support
            return cls(size, value)
        if not isinstance(value, dict) or value.get("encoding") != "bitmap-zlib-v1":
            raise ValueError("invalid assignment checkpoint")
        result = cls(size)
        try:
            encoded = base64.b64decode(value["bits"], validate=True)
            decoder = zlib.decompressobj()
            bits = decoder.decompress(encoded, len(result._bits) + 1)
            if (len(bits) != len(result._bits) or not decoder.eof or decoder.unused_data
                    or (size % 8 and bits[-1] >> (size % 8))):
                raise ValueError("invalid assignment bitmap")
        except (binascii.Error, zlib.error, TypeError, KeyError) as exc:
            raise ValueError("invalid assignment bitmap") from exc
        result._bits[:] = bits
        result._count = sum(byte.bit_count() for byte in bits)
        return result
