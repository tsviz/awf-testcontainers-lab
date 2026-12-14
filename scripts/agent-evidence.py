import difflib
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys


TARGET = "agent-loop/payload.go"


def digest(path):
    if path.is_symlink() or not path.is_file():
        raise SystemExit(f"Expected a regular file: {path}")
    return hashlib.sha256(path.read_bytes()).hexdigest()


def snapshot(root, state):
    state.mkdir(parents=True, mode=0o700)
    files = subprocess.check_output(["git", "-C", str(root), "ls-files", "-z"])
    paths = [path.decode() for path in files.split(b"\0") if path]
    if TARGET not in paths:
        raise SystemExit("Application fixture must be tracked before taking a snapshot")
    manifest = {path: digest(root / path) for path in paths}
    for path in paths:
        if path.startswith("agent-loop/"):
            destination = state / "source" / path
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(root / path, destination)
    (state / "manifest.json").write_text(json.dumps(manifest))
    shutil.copyfile(__file__, state / "verify.py")
    shutil.copyfile(root / "scripts/guest-vm.sh", state / "guest-vm.sh")


def verify(root, state, output):
    manifest = json.loads((state / "manifest.json").read_text())
    changed = [path for path, before in manifest.items() if digest(root / path) != before]
    if changed != [TARGET]:
        raise SystemExit(f"Expected only {TARGET} to change; observed: {changed}")
    original = state / "source" / "agent-loop"
    stage = root / ".agent-verified"
    if stage.exists() or stage.is_symlink():
        raise SystemExit("Refusing to reuse a pre-existing verification staging path")
    shutil.copytree(original, stage)
    shutil.copyfile(root / TARGET, stage / "payload.go")
    output.mkdir(parents=True, exist_ok=True)
    patch = "".join(difflib.unified_diff(
        (original / "payload.go").read_text().splitlines(keepends=True),
        (stage / "payload.go").read_text().splitlines(keepends=True),
        fromfile=f"a/{TARGET}", tofile=f"b/{TARGET}",
    ))
    (output / "agent.patch").write_text(patch)
    (output / "verification.json").write_text(json.dumps({
        "only_changed_tracked_file": TARGET,
        "immutable_files_checked": len(manifest) - 1,
        "scope": "file integrity only; final AWF test result is recorded in after.log",
    }, indent=2) + "\n")
    print("Immutable-file checks passed; staged original tests with the changed application.")


if __name__ == "__main__":
    operation, root, state, *rest = sys.argv[1:]
    if operation == "snapshot" and not rest:
        snapshot(Path(root), Path(state))
    elif operation == "verify" and len(rest) == 1:
        verify(Path(root), Path(state), Path(rest[0]))
    else:
        raise SystemExit("Usage: agent-evidence.py snapshot ROOT STATE | verify ROOT STATE OUTPUT")
