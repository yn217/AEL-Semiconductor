"""Bounded lexical context for display-only SystemVerilog source coloring."""
import re

SPECIAL = re.compile(rb'[/\"\\]')
SPACE = re.compile(rb'\s')
# A complete block of blank lines and line comments cannot change the
# incoming normal state. This fast path is only used outside strings/comments.
COMMENT_ONLY_BLOCK = re.compile(rb'(?:[ \t]*(?://[^\r\n]*)?\r?\n)+')
NON_COMMENT_LINE = re.compile(rb'(?m)^[ \t]*(?:[^ \t/\r\n]|/(?!/)|\r(?!\n))')
# Outside a string or block comment, these are the only bytes that can
# change the cross-line display state. False positives inside // are safe.
STATE_CHANGE = re.compile(rb'/\*|["\\]')


def state_change_offset(raw):
    """Find a possible state change, quickly rejecting ordinary code blocks."""
    # Byte substring searches use optimized native routines. Most RTL blocks
    # contain none of these bytes, making the general regex scan unnecessary.
    if b'/*' not in raw and b'"' not in raw and b'\\' not in raw:
        return -1
    return STATE_CHANGE.search(raw).start()


def scan_line(stream, state):
    """Consume one line in chunks, returning context before the following line."""
    mode = "block" if state.get("block") else "string" if state.get("string") else "normal"
    carry = b""
    while True:
        chunk = stream.readline(65536)
        if not chunk:
            return {"block": mode == "block", "string": False}
        final = chunk.endswith(b"\n") or len(chunk) < 65536
        data = carry + chunk
        if final:
            data = data.removesuffix(b"\n").removesuffix(b"\r")
            carry = b""
        else:
            data, carry = data[:-2], data[-2:]
        pos = 0
        while pos < len(data):
            if mode == "line":
                break
            if mode == "block":
                end = data.find(b"*/", pos)
                if end < 0:
                    # A terminator may straddle the next chunk.
                    if not final and data.endswith(b"*"):
                        carry = b"*" + carry
                    break
                mode, pos = "normal", end + 2
            elif mode == "identifier":
                end = SPACE.search(data, pos)
                if not end:
                    break
                mode, pos = "normal", end.start()
            elif mode == "string":
                char = data[pos]
                pos += 1
                if char == 92:
                    if pos == len(data):
                        if final:
                            return {"block": False, "string": True}
                        carry = b"\\" + carry
                        break
                    pos += 1
                elif char == 34:
                    mode = "normal"
            else:
                match = SPECIAL.search(data, pos)
                if not match:
                    break
                pos = match.start()
                if data[pos:pos + 2] == b"//":
                    mode, pos = "line", len(data)
                elif data[pos:pos + 2] == b"/*":
                    mode, pos = "block", pos + 2
                elif data[pos] == 34:
                    mode, pos = "string", pos + 1
                elif data[pos] == 92:
                    mode, pos = "identifier", pos + 1
                elif pos + 1 == len(data) and not final:
                    carry = data[pos:] + carry
                    break
                else:
                    pos += 1
        if final:
            return {"block": mode == "block", "string": False}
