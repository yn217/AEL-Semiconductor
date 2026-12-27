"""Read-only SDC command inventory. No Tcl evaluation is performed."""
import argparse
from collections import OrderedDict
import json
import re
import threading

COMMANDS = frozenset("""create_clock create_generated_clock set_clock_groups set_false_path
    set_multicycle_path set_input_delay set_output_delay set_max_delay set_min_delay
    set_clock_uncertainty set_clock_latency set_clock_transition set_case_analysis
    set_disable_timing set_max_transition set_max_capacitance set_load set_driving_cell
    set_input_transition set_units set_propagated_clock""".split())
SELECTOR = re.compile(r"\[(get_(?:ports|pins|cells|clocks|nets))\s+(\{[^{}\[\]$]*\}|[A-Za-z0-9_./*?:-]+)\s*\]")
CLOCK_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_.\[\]]*")
MAX_BYTES = 32 * 1024**2
MAX_COMMANDS = 50000
MAX_COMMAND = 65536


def commands(stream):
    """Split Tcl commands at top-level newlines/semicolons, retaining line spans."""
    buf, start, braces, brackets, quoted, escaped = [], None, 0, 0, False, False
    size = 0
    for line_no, raw in enumerate(stream, 1):
        size += len(raw)
        if size > MAX_BYTES or len(raw) > MAX_COMMAND:
            raise ValueError("SDC exceeds input or line limit")
        line = raw.decode("utf-8-sig" if line_no == 1 else "utf-8")
        if not buf and line.lstrip().startswith("#"):
            continue
        for char in line:
            if start is None and char.isspace():
                continue
            if start is None:
                start = line_no
            if escaped:
                if char in "\r\n":
                    if char == "\r":
                        continue
                    buf[-1] = " "
                else:
                    buf.append(char)
                escaped = False
                continue
            if char == "\\":
                buf.append(char)
                escaped = True
            elif braces:
                buf.append(char)
                if char == "{":
                    braces += 1
                elif char == "}":
                    braces -= 1
            elif char == "{" and not quoted:
                braces = 1
                buf.append(char)
            elif char == '"':
                quoted = not quoted
                buf.append(char)
            elif char == "[":
                brackets += 1
                buf.append(char)
            elif char == "]":
                if not brackets:
                    raise ValueError("Unbalanced SDC bracket at line " + str(line_no))
                brackets -= 1
                buf.append(char)
            elif char in ";\n" and not brackets and not quoted:
                text = "".join(buf).strip()
                if text:
                    yield start, line_no, text
                buf, start = [], None
            else:
                buf.append(char)
            if len(buf) > MAX_COMMAND or braces > 64 or brackets > 64:
                raise ValueError("SDC command exceeds complexity limit")
    if braces or brackets or quoted or escaped:
        raise ValueError("Unterminated SDC command")
    if buf and "".join(buf).strip():
        yield start, line_no, "".join(buf).strip()


def inspect(source):
    result = []
    with source.path.open("rb") as stream:
        source.check(stream)
        # Bound readline allocation even for malformed files without newlines.
        def lines():
            while raw := stream.readline(MAX_COMMAND + 1):
                yield raw
        for first, last, text in commands(lines()):
            if len(result) >= MAX_COMMANDS:
                raise ValueError("SDC command count exceeds limit")
            name = re.match(r"[A-Za-z_][A-Za-z0-9_:]*", text)
            name = name[0] if name else ""
            selectors = [dict(kind=m[1], expression=m[2]) for m in SELECTOR.finditer(text)]
            remainder = SELECTOR.sub("", text)
            dynamic = bool("$" in remainder or "[" in remainder or "\\" in remainder)
            status = "unsupported" if name not in COMMANDS else "dynamic" if dynamic else "syntax_only"
            result.append(dict(command=name, firstLine=first, lastLine=last, status=status,
                               selectors=selectors[:32], text=text[:512], truncated=len(text) > 512))
        source.check(stream)
    return result


def clock_declarations(items, artifact_id):
    """Clock names and declared asynchronous relations as written in static SDC commands, in domain_model's input shape.
    Each record keeps anchorRef 'artifact:line' of its command. Dynamic/unsupported commands, unnamed clocks and
    set_clock_groups without -asynchronous declare nothing; frequency is not derived (period units are not resolved)."""
    clocks, relations = {}, []
    for row in items:
        if row["status"] != "syntax_only" or row["truncated"]:
            continue
        text, anchor = row["text"], f"{artifact_id}:{row['firstLine']}"
        if row["command"] in ("create_clock", "create_generated_clock"):
            named = re.search(r"-name\s+(\{[^{}]*\}|\S+)", text)
            name = named[1].strip("{} ") if named else None
            if name and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.\[\]]*", name):
                period = re.search(r"-period\s+(\S+)", text)
                clocks.setdefault(name, dict(periodText=period[1] if period else None, anchorRef=anchor,
                                             command=row["command"]))
        elif row["command"] == "set_clock_groups" and re.search(r"(?:^|\s)-asynchronous(?:\s|$)", text):
            groups = []
            for part in re.split(r"(?:^|\s)-group\s+", text)[1:]:
                part = re.split(r"\s-[a-z]", part)[0].strip()
                selector = re.fullmatch(r"\[get_clocks\s+(\{[^{}]*\}|[^\s\[\]{}]+)\s*\]", part)
                value = selector[1] if selector else part
                if value.startswith("{") and value.endswith("}"):
                    names = value[1:-1].split()
                elif not selector and part.startswith("["):
                    names = []
                else:
                    names = [value]
                if not names or any(not CLOCK_NAME.fullmatch(n) for n in names):
                    groups = []
                    break
                groups.append(names)
            # Wildcards, other object types and overlapping groups cannot establish
            # an explicit relation between named clocks without Tcl evaluation.
            if len(set(n for group in groups for n in group)) != sum(map(len, groups)):
                continue
            for i, left in enumerate(groups):
                for right in groups[i + 1:]:
                    for a in left:
                        for b in right:
                            relations.append(dict(id=f"{anchor}:{a}|{b}", a=a, b=b, relation="asynchronous", anchorRef=anchor))
    return clocks, relations


def page(items, offset=0, size=100):
    if not 0 <= offset <= MAX_COMMANDS or not 1 <= size <= 100:
        raise ValueError("Invalid SDC page")
    return dict(items=items[offset:offset+size], total=len(items),
                nextOffset=offset+size if offset+size < len(items) else None)


class Jobs:
    def __init__(self):
        self.lock = threading.Lock()
        self.entries = OrderedDict()

    def start(self, source, retry=False):
        key = source.hash
        with self.lock:
            entry = self.entries.get(key)
            if entry and (entry["state"] != "failed" or not retry):
                self.entries.move_to_end(key)
                return entry
            if any(e["state"] == "running" for e in self.entries.values()):
                return dict(state="busy")
            entry = dict(state="running")
            self.entries[key] = entry
            self.entries.move_to_end(key)
            while len(self.entries) > 2:
                self.entries.popitem(last=False)
            def worker():
                try:
                    items = inspect(source)
                    update = dict(state="ready", items=items)
                except Exception as exc:
                    update = dict(state="failed", message=str(exc)[:256])
                with self.lock:
                    entry.update(update)
            threading.Thread(target=worker, daemon=True, name="sael-sdc-index").start()
            return entry


jobs = Jobs()


def main():
    import model_loader
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True)
    parser.add_argument("--profile")
    parser.add_argument("--artifact", required=True)
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--clock-declarations", action="store_true",
                        help="Show explicit clock declarations and asynchronous relations")
    args = parser.parse_args()
    model = model_loader.load(args.project, args.profile)
    source = model.sources.get(args.artifact)
    if not source or source.path.suffix.lower() != ".sdc":
        parser.error("Registered SDC artifact required")
    items = inspect(source)
    if args.clock_declarations:
        clocks, relations = clock_declarations(items, args.artifact)
        result = dict(clocks=clocks, relations=relations)
    else:
        result = page(items, args.offset)
    print(json.dumps(result, ensure_ascii=True))


if __name__ == "__main__":
    main()
