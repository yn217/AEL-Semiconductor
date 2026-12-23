"""SAEL package root. Implementation moves here from the flat repository root incrementally (DIR-03)."""


def __getattr__(name):
    # Legacy `import sael` resolved to the flat CLI module; keep its attributes reachable.
    if name.startswith("__"):
        raise AttributeError(name)
    from importlib import import_module
    return getattr(import_module("sael.cli.main"), name)
