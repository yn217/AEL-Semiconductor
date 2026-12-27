"""Independent, explicit synthetic oracles. Missing rules remain undefined."""
from itertools import product

STATES = ("DEFINED", "UNDEFINED", "CONFLICT", "AMBIGUOUS", "OUT_OF_SCOPE")


def resolve(rules, inputs, output):
    matches = [r for r in rules if r["output"] == output and
               all(k in inputs and inputs[k] == v for k, v in r["when"].items())]
    values = {str(r["value"]) for r in matches}
    if not matches:
        return dict(state="UNDEFINED", value=None, refs=[])
    if len(values) > 1:
        return dict(state="CONFLICT", value=None, refs=[r["id"] for r in matches])
    return dict(state="DEFINED", value=matches[0]["value"], refs=[r["id"] for r in matches])


def fifo(inputs, output):
    # Independently enumerated from the synthetic FIFO gap case and its explicit wrap rule.
    if output == "wr_accept":
        if "reset" not in inputs or "wr_req" not in inputs or (not inputs["reset"] and "full" not in inputs):
            return dict(state="UNDEFINED", value=None, refs=[])
        from golden_dataset import fifo_write_oracle
        state, value = fifo_write_oracle(inputs.get("reset"), inputs.get("wr_req"),
                                        inputs.get("full"), inputs.get("rd_accept"))
        return dict(state=state, value=int(value) if value is not None else None,
                    refs=["reset-no-write" if inputs.get("reset") else "normal-write"] if state == "DEFINED" else [])
    rules = [
        dict(id="last-wrap", output="wr_ptr_next", when={"write_accepted": 1, "last_entry": 1}, value=0),
    ]
    return resolve(rules, inputs, output)


def fifo_table():
    keys = ("reset", "full", "wr_req", "rd_accept")
    return [dict(inputs=dict(zip(keys, values)), output="wr_accept",
                 **fifo(dict(zip(keys, values)), "wr_accept")) for values in product((0, 1), repeat=4)]


def transition(model, state, inputs):
    rules = [dict(id=t["id"], output="next", when=t["when"], value=t["to"])
             for t in model["transitions"] if t["from"] == state]
    return resolve(rules, inputs, "next")
