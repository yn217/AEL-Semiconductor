"""Bounded, shared byte blocks for repeated searches of immutable source versions."""
from collections import OrderedDict
from threading import Lock


class SearchBlocks:
    def __init__(self, block_size=65536, max_bytes=32 * 1024 * 1024):
        if block_size < 1 or max_bytes < 0:
            raise ValueError("Invalid search cache limits")
        self.block_size = block_size
        self.max_bytes = max_bytes
        self.blocks = OrderedDict()
        self.bytes = 0
        self.lock = Lock()

    def read(self, stream, identity, size):
        """Read at the current position, preserving normal binary stream semantics.

        The caller must validate the source version before and after the scan.
        Identity includes the path, source stamp and digest.
        """
        if size < 0:
            raise ValueError("Bounded reads required")
        position = stream.tell()
        parts = []
        remaining = size
        while remaining:
            block_start = position // self.block_size * self.block_size
            key = (identity, block_start)
            with self.lock:
                block = self.blocks.get(key)
                if block is not None:
                    self.blocks.move_to_end(key)
            if block is None:
                stream.seek(block_start)
                block = stream.read(self.block_size)
                if block and len(block) <= self.max_bytes:
                    with self.lock:
                        if key not in self.blocks:
                            while self.blocks and self.bytes + len(block) > self.max_bytes:
                                _, old = self.blocks.popitem(last=False)
                                self.bytes -= len(old)
                            self.blocks[key] = block
                            self.bytes += len(block)
            start = position - block_start
            piece = block[start:start + remaining]
            if not piece:
                break
            parts.append(piece)
            position += len(piece)
            remaining -= len(piece)
        stream.seek(position)
        return b"".join(parts)


search_blocks = SearchBlocks()
