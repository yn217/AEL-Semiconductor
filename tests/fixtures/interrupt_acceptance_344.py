"""Independent one-cycle oracle for the tentative docs/45 acceptance fixture."""

NOTIFY = dict(triggerKind='edge', polarity='high', maskStage='notify_gate',
              clearSetPriority='hw_set', resetPending=0)


def edge_notify(pending, event, previous, mask, clear, priority):
    """Mask gates notification only. A simultaneous clear/set uses the stated priority."""
    rise = event == 1 and previous == 0
    if rise and clear:
        nxt = {'hw_set': 1, 'sw_clear': 0}.get(priority, 'unknown')
    else:
        nxt = 0 if clear else 1 if rise else pending
    return dict(rawEvent=event, pending=nxt, mask=mask, irq='unknown' if nxt == 'unknown' else int(nxt and not mask),
                ack=clear)
