"""Check the directed FIFO data-order trace against the written FIFO contract.

The trace is measured by the RTL bench. The reference queue uses only the
fixed stimulus and specification rules, independently of DUT acceptance.
"""

STIMULUS = ((0, 0, 0, 0), (1, 1, 0, 0x11), (1, 1, 0, 0x22), (1, 1, 0, 0x33),
            (1, 0, 1, 0), (1, 0, 1, 0), (1, 0, 1, 0))


def assess(output):
    """Return the first mismatch or require the entire directed trace to pass."""
    observations = []
    for line in output.splitlines():
        if not line.startswith('DATA_OBS '):
            continue
        parts = line.split()
        try:
            if len(parts) != 10:
                raise ValueError()
            values = tuple(map(int, parts[1:]))
            cycle, rst, wr, rd, data, wa, ra, valid, response = values
            if (cycle != len(observations) or cycle >= len(STIMULUS)
                    or (rst, wr, rd, data) != STIMULUS[cycle]
                    or any(bit not in (0, 1) for bit in (wa, ra, valid))
                    or not 0 <= response < 2**32):
                raise ValueError()
        except ValueError:
            return dict(status='inconclusive', reason='Invalid or out-of-order data observation')
        observations.append((wa, ra, valid, response))

    fifo, evidence = [], []
    for cycle, (wa, ra, valid, response) in enumerate(observations):
        rst, wr, rd, data = STIMULUS[cycle]
        write = int(bool(rst and wr and len(fifo) < 8))
        read = int(bool(rst and rd and fifo))
        expected_data = None
        if not rst:
            fifo.clear()
        else:
            if read:
                expected_data = fifo.pop(0)
            if write:
                fifo.append(data)
        fields = [('wr_accept', write, wa), ('rd_accept', read, ra), ('rd_valid', read, valid)]
        if read:
            fields.append(('rd_data', expected_data, response))
        evidence.append(dict(cycle=cycle, input=dict(rst_n=rst, wr_en=wr, rd_en=rd, wr_data=data),
                             observed=dict(wr_accept=wa, rd_accept=ra, rd_valid=valid, rd_data=response),
                             expected=dict(wr_accept=write, rd_accept=read, rd_valid=read, rd_data=expected_data)))
        for signal, expected, observed in fields:
            if expected != observed:
                return dict(status='violating', cycle=cycle, signal=signal, expected=expected, observed=observed,
                            observedCycles=len(observations), evidence=evidence)
    if len(observations) != len(STIMULUS):
        return dict(status='inconclusive', reason='Incomplete data trace', observedCycles=len(observations), evidence=evidence)
    return dict(status='conformant', observedCycles=len(observations), evidence=evidence)
