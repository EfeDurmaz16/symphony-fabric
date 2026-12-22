"""Summarize individual recovery trials. Negative offsets indicate prework."""

import argparse
import json
from pathlib import Path


def trial(root):
    path = root / "provider.log"
    if not path.exists():
        path = root / "recover.jsonl"
    events = [json.loads(line) for line in path.read_text().splitlines()]
    outcome = json.loads((root / "treatment.json").read_text())
    (live,) = {e["live"] for e in events}

    def one(**fields):
        (event,) = [e for e in events if fields.items() <= e.items()]
        return event

    source = one(name="e2b", deleted=True)
    target = one(name="daytona", deleted=True)
    before = one(phase="a")
    after = one(phase="b")
    if not (
        outcome["valid_patch"]
        and before["sessionHash"] == after["sessionHash"]
        and after["historyVerified"]
        and (not live or (source["verified404"] and target["verified404"]))
    ):
        raise ValueError(f"Incomplete verification in {root}")

    start = source["ms"]
    opened = one(name="daytona", opened=True)["ms"]
    (ready,) = [e["runtimeReadyMs"] for e in events if "runtimeReadyMs" in e]
    (restored,) = [e["ms"] for e in events if "restoreMs" in e]
    checkpoint = next(e["ms"] for e in events if "checkpoint" in e)
    end = one(syntaxVerified=True)["ms"]
    if not start <= after["ms"] <= end <= target["ms"]:
        raise ValueError(f"Invalid recovery ordering in {root}")

    opening = next(
        (e["ms"] for e in events if e.get("opening") and e.get("name") == "daytona"),
        None,
    )
    snapshot = sum(e.get("daySnapshotMs", 0) for e in events)
    stage = root / "stage"
    return {
        "path": str(root),
        "stage": stage.read_text().strip() if stage.exists() else "A",
        "live": live,
        "edit": next(e["edit"] for e in events if "edit" in e),
        "daytona_open_offset_ms": opened - start,
        "runtime_ready_offset_ms": ready,
        "restore_offset_ms": restored - start,
        "checkpoint_to_loss_ms": start - checkpoint,
        "checkpoint_to_verified_ms": end - checkpoint,
        "verified_ms": end - start,
        "snapshot_creation_ms": snapshot,
        "verified_less_snapshot_ms": end - start - snapshot,
        "daytona_open_ms": opened - opening if opening is not None else None,
        "prepared_offset_ms": next(
            (e["ms"] - start for e in events if e.get("prepared")), None
        ),
        "daytona_open_to_delete_ms": target["ms"] - opened,
        "total_ms": outcome["ms"],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", type=Path, nargs="+")
    trials = [trial(path) for path in parser.parse_args().runs]
    if len({(r["live"], r["edit"]) for r in trials}) != 1:
        parser.error("Use only matching edits and a single execution mode")
    print(json.dumps(trials, indent=2))
