"""Read-only EXT-154 indexed timeline over a fixed history snapshot."""
import base64
from collections import defaultdict
from copy import deepcopy
import hashlib
import json

from sael.analysis.operation_history import verify_chain


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=True,
                                    separators=(",", ":"), allow_nan=False).encode()).hexdigest()


class HistoryTimeline:
    def __init__(self, history):
        # Own the snapshot so subsequent caller mutations cannot change a page.
        self._history = deepcopy(history)
        events = self._history["events"]
        self._scope = _digest(self._history)
        self._categories, self._targets = defaultdict(list), defaultdict(list)
        self._pairs = defaultdict(list)
        for i, event in enumerate(events):
            self._categories[event["category"]].append(i)
            for target in set(event["targets"]):
                self._targets[target].append(i)
                self._pairs[event["category"], target].append(i)
        self._problems = verify_chain(events)

    def page(self, *, category=None, target=None, cursor=None, size=50):
        if type(size) is not int or not 1 <= size <= 100:
            raise ValueError("Invalid page size")
        scope = _digest([self._scope, category, target])
        offset = 0
        if cursor is not None:
            try:
                if not isinstance(cursor, str) or len(cursor) > 512:
                    raise ValueError("Invalid cursor")
                state = json.loads(base64.urlsafe_b64decode(cursor.encode()).decode())
                if state["scope"] != scope or type(state["offset"]) is not int:
                    raise ValueError("History scope changed")
                offset = state["offset"]
            except (ValueError, TypeError, KeyError, UnicodeError) as error:
                raise ValueError("Invalid or stale history cursor") from error
        events = self._history["events"]
        if category is None and target is None:
            count = len(events)
            selected = range(offset, min(offset + size, count))
        else:
            if category is not None and target is not None:
                indexes = self._pairs.get((category, target), ())
            elif category is not None:
                indexes = self._categories.get(category, ())
            else:
                indexes = self._targets.get(target, ())
            count = len(indexes)
            selected = indexes[offset:offset+size]
        if not 0 <= offset <= count:
            raise ValueError("Offset outside history")
        end = min(offset + size, count)
        following = None if end == count else base64.urlsafe_b64encode(json.dumps(
            dict(scope=scope, offset=end), separators=(",", ":")).encode()).decode()
        return deepcopy(dict(events=[events[i] for i in selected], total=count, next=following,
                             diagnostics=self._history["diagnostics"], chainProblems=self._problems,
                             assurance="local_unverified"))


def timeline(history, **options):
    """Convenience entry point; retain HistoryTimeline for repeated page requests."""
    return HistoryTimeline(history).page(**options)
