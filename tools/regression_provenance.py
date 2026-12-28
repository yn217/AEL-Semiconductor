"""Record the Git baseline and tracked changes for a DIR-08 report."""
import json
from pathlib import Path
import subprocess


def git(root, *args):
    return subprocess.run(["git", *args], cwd=root, check=True, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE).stdout


def parse_changes(raw):
    """Parse --name-status --no-renames -z without splitting path whitespace."""
    parts = raw.decode("utf-8").split("\0")
    if parts[-1] == "":
        parts.pop()
    if len(parts) % 2:
        raise ValueError("Malformed Git change list")
    return [{"status": parts[i], "path": parts[i + 1]} for i in range(0, len(parts), 2)]


def collect(root, baseline=None):
    """Describe committed changes separately from the current tracked worktree."""
    root = Path(root)
    try:
        if baseline is None:
            ledger = json.loads((root / "inventory/dir-migration-ledger.json").read_text(encoding="utf8"))
            baseline = ledger["base_sha"]
        base = git(root, "rev-parse", "--verify", "--end-of-options", baseline + "^{commit}").decode().strip()
        head = git(root, "rev-parse", "--verify", "HEAD^{commit}").decode().strip()
        changes = parse_changes(git(root, "diff", "--name-status", "--no-renames", "-z", base, head, "--"))
        dirty = bool(git(root, "status", "--porcelain=v1", "--untracked-files=no"))
        worktree = parse_changes(git(root, "diff", "--name-status", "--no-renames", "-z", head, "--"))
        return {"status": "available", "baseline_sha": base, "head_sha": head,
                "committed_changes": changes, "tracked_worktree_dirty": dirty,
                "tracked_worktree_changes": worktree, "untracked_files_included": False}
    except (OSError, subprocess.CalledProcessError, ValueError, KeyError) as exc:
        return {"status": "unavailable", "reason": str(exc)}
