"""GUI-024 (#666): operation-flow rules as a testable model: fixed work queue, save-and-next, shortcut guards.

Pure library. It is not wired to the Core, API or viewer, and it decides nothing about approval: it only
encodes when navigation may advance and when a global shortcut may fire (issue text: OP08, OP11, OP12,
OP17, sections 4 and 6). Shortcut bindings are candidates, not adopted.
"""
from dataclasses import dataclass, field

DANGEROUS = frozenset({'approve', 'reject', 'delete', 'external_send'})
JUDGEMENT = DANGEROUS | {'decide'}
SAVE_FAILURES = ('failed', 'conflict', 'stale')


class FlowError(Exception):
    pass


def validate_bindings(bindings):
    """bindings: {action: key}. A dangerous action may not use a bare single-character global key."""
    seen = {}
    for action, key in bindings.items():
        if not isinstance(key, str) or not key:
            raise FlowError(f'{action}: empty binding')
        if key in seen:
            raise FlowError(f'{key} bound to both {seen[key]} and {action}')
        seen[key] = action
        if action in DANGEROUS and len(key) == 1:
            raise FlowError(f'{action}: single-character global shortcut is not allowed')
    return dict(bindings)


def shortcut_allowed(action, ctx):
    """ctx keys: composing (IME), in_input, in_code_editor, modal_open."""
    if ctx.get('composing'):
        return False, 'ime_composition'
    if action in JUDGEMENT:
        if ctx.get('in_input') or ctx.get('in_code_editor'):
            return False, 'editing_surface'
        if ctx.get('modal_open'):
            return False, 'modal_open'
    return True, None


def escape_target(layers):
    """layers: temporary UI stack, topmost last. Escape cancels only the topmost one."""
    return layers[-1] if layers else None


@dataclass
class Queue:
    """Order is fixed at creation; newly found items are held aside and never reorder the run."""
    ids: tuple
    pos: int = 0
    added: list = field(default_factory=list)
    saved: dict = field(default_factory=dict)

    @classmethod
    def snapshot(cls, ids):
        ids = tuple(ids)
        if len(set(ids)) != len(ids):
            raise FlowError('duplicate ids in queue snapshot')
        return cls(ids)

    @property
    def current(self):
        return self.ids[self.pos] if self.pos < len(self.ids) else None

    def note_new(self, item_id):
        if item_id not in self.ids and item_id not in self.added:
            self.added.append(item_id)

    def save(self, key, persist, advance=False):
        """persist() -> 'ok' or one of SAVE_FAILURES. Advance only after a confirmed 'ok'; a repeated key is a no-op."""
        item = self.current
        if item is None:
            raise FlowError('queue exhausted')
        if key in self.saved:
            return {'result': 'duplicate', 'item': self.saved[key], 'current': item}
        result = persist()
        if result != 'ok':
            if result not in SAVE_FAILURES:
                raise FlowError(f'unknown save result {result!r}')
            return {'result': result, 'item': item, 'current': item, 'draft': 'kept'}
        self.saved[key] = item
        if advance:
            self.pos += 1
        return {'result': 'ok', 'item': item, 'current': self.current}


def carry_context(source, **overrides):
    """Context handed to a new draft. Only identity fields are copied; expected values are never inferred."""
    keys = ('project', 'snapshot', 'profile', 'instance', 'target', 'condition', 'event', 'run', 'anchor')
    ctx = {k: source[k] for k in keys if k in source}
    ctx.update({k: v for k, v in overrides.items() if k in keys})
    ctx['expected'] = None
    return ctx
