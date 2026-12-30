"""Incremental reader for the structured RTL checkpoint JSON format."""
import codecs
import json


class CheckpointReader:
    """Decode large range/index arrays individually from bounded UTF-8 chunks."""

    def __init__(self, chunks, slices):
        self.chunks = iter(chunks)
        self.decoder = codecs.getincrementaldecoder("utf-8")()
        self.json = json.JSONDecoder()
        self.slices = slices
        self.buffer = ""
        self.pos = 0
        self.eof = False

    def fill(self):
        if self.eof:
            return False
        if self.pos >= 65536:
            self.buffer = self.buffer[self.pos:]
            self.pos = 0
        try:
            self.buffer += self.decoder.decode(next(self.chunks))
        except StopIteration:
            self.buffer += self.decoder.decode(b"", final=True)
            self.eof = True
        return not self.eof

    def peek(self):
        while True:
            while self.pos < len(self.buffer) and self.buffer[self.pos] in " \t\r\n":
                self.pos += 1
            if self.pos < len(self.buffer):
                return self.buffer[self.pos]
            if not self.fill():
                return ""

    def consume(self, char):
        if self.peek() != char:
            raise ValueError("invalid RTL checkpoint JSON")
        self.pos += 1

    def value(self):
        self.peek()
        while True:
            try:
                value, end = self.json.raw_decode(self.buffer, self.pos)
            except json.JSONDecodeError:
                if len(self.buffer) - self.pos > 16 * 1024 * 1024:
                    raise ValueError("oversized RTL checkpoint value") from None
                if not self.fill():
                    raise ValueError("invalid RTL checkpoint JSON") from None
                continue
            # A number at a chunk boundary may continue in the next chunk.
            if end == len(self.buffer) and not self.eof:
                self.fill()
                continue
            if end < len(self.buffer) and self.buffer[end] not in " \t\r\n,]}:":
                if len(self.buffer) - self.pos > 16 * 1024 * 1024:
                    raise ValueError("oversized RTL checkpoint value")
                if self.fill():
                    continue
                raise ValueError("invalid RTL checkpoint JSON token")
            self.pos = end
            return value

    def array_items(self):
        self.consume("[")
        if self.peek() != "]":
            while True:
                yield self.value()
                if self.peek() != ",":
                    break
                self.pos += 1
        self.consume("]")

    def read(self, path=()):
        if len(path) > 16:
            raise ValueError("invalid RTL checkpoint nesting")
        if path == ("task", "slices"):
            return self.slices(self.array_items())
        if path in (("task", "heavyIndices"), ("plan", "unprocessedIndices")) or (
                len(path) == 4 and path[:2] == ("plan", "assignments") and path[3] == "sliceIndices"):
            from array import array
            indices = array("Q")
            for item in self.array_items():
                if type(item) is not int or not 0 <= item < 2**64:
                    raise ValueError("invalid RTL checkpoint index")
                indices.append(item)
            return indices
        if path == ("plan", "assignments"):
            self.consume("[")
            items = []
            if self.peek() != "]":
                while True:
                    items.append(self.read(path + (len(items),)))
                    if self.peek() != ",":
                        break
                    self.pos += 1
            self.consume("]")
            return items
        is_object = path in ((), ("task",), ("plan",)) or (
            len(path) == 3 and path[:2] == ("plan", "assignments"))
        if not is_object:
            return self.value()
        self.consume("{")
        result = {}
        if self.peek() != "}":
            while True:
                key = self.value()
                if not isinstance(key, str) or key in result:
                    raise ValueError("invalid RTL checkpoint key")
                self.consume(":")
                result[key] = self.read(path + (key,))
                if self.peek() != ",":
                    break
                self.pos += 1
        self.consume("}")
        return result

    def document(self):
        result = self.read()
        if self.peek():
            raise ValueError("trailing RTL checkpoint JSON")
        return result
