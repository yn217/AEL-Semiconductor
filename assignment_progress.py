"""Compact progress for densely numbered assignments within a fixed plan."""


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

    def copy(self):
        result = AssignmentProgress(self.size)
        result._bits = self._bits.copy()
        result._count = self._count
        return result
