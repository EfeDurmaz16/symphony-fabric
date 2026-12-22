"""Ten isolated one-expression repairs. Never import or execute a candidate."""

import argparse
import ast
import os
import stat
from pathlib import Path
from typing import NamedTuple


class Case(NamedTuple):
    signature: str
    bug: str
    fix: str
    requirement: str

    def source(self, fixed=False):
        return f"def {self.signature}:\n    return {self.fix if fixed else self.bug}\n"

    def task(self):
        return (
            f"# Repair {self.signature}\n\n{self.requirement}\n"
            f"Change only the return expression in repair.py. Use exactly `{self.fix}`.\n"
            "Do not run commands that execute this file. No other edits.\n"
        )


CASES = (
    Case(
        "expired(now, deadline)",
        "now > deadline",
        "now >= deadline",
        "A lease expires at its deadline, including at equality.",
    ),
    Case(
        "free_slots(limit, active)",
        "limit - active",
        "max(0, limit - active)",
        "A pool temporarily above its limit must report zero free slots.",
    ),
    Case(
        "page_count(total, size)",
        "total // size",
        "(total + size - 1) // size",
        "Count partial pages. Total is nonnegative and page size is positive.",
    ),
    Case(
        "can_retry(attempts, limit)",
        "attempts <= limit",
        "attempts < limit",
        "The attempt cap includes the initial attempt. Never exceed it.",
    ),
    Case(
        "overlaps(start, end, other_start, other_end)",
        "start <= other_end and other_start <= end",
        "start < other_end and other_start < end",
        "Two nonempty half-open reservations that only touch do not overlap.",
    ),
    Case(
        "accept_update(current, incoming)",
        "incoming >= current",
        "incoming > current",
        "Only a strictly newer revision may replace the current value.",
    ),
    Case(
        "retry_delay(base, cap, step)",
        "max(cap, base * 2 ** step)",
        "min(cap, base * 2 ** step)",
        "Cap the exponential delay instead of enforcing a minimum.",
    ),
    Case(
        "worker_key(label)",
        "label.lower()",
        "label.strip().casefold()",
        "Trim surrounding whitespace and normalize labels for Unicode caseless matching.",
    ),
    Case(
        "mean_duration(total, count)",
        "total / count",
        "total / count if count else 0",
        "Return zero if there are no samples.",
    ),
    Case(
        "unique_hosts(hosts)",
        "list(set(hosts))",
        "list(dict.fromkeys(hosts))",
        "Deduplicate host strings while retaining their first-seen order.",
    ),
)


def read_regular(path):
    with os.fdopen(
        os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb"
    ) as f:
        if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
            raise ValueError("Expected a regular file")
        data = f.read(8193)
        if len(data) > 8192:
            raise ValueError("Candidate exceeds 8192 bytes")
        return data.decode("utf-8")


def validate(case, root):
    if read_regular(root / "TASK.md") != case.task():
        raise ValueError("Task instructions changed")
    candidate = read_regular(root / "repair.py")
    if ast.dump(ast.parse(candidate)) != ast.dump(ast.parse(case.source(True))):
        raise ValueError("Unexpected repair syntax")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("init", "check"))
    parser.add_argument("index", type=int, choices=range(1, 11))
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    case = CASES[args.index - 1]
    root = args.directory
    try:
        if root.is_symlink():
            raise ValueError("Refusing symlink workspace")
        if args.action == "init":
            root.mkdir(parents=True, exist_ok=True)
            for name, content in (
                ("TASK.md", case.task()),
                ("repair.py", case.source()),
            ):
                with (root / name).open("x", encoding="utf-8") as output:
                    output.write(content)
        else:
            validate(case, root)
    except (ValueError, SyntaxError, OSError, RecursionError) as error:
        parser.exit(1, f"Task {args.index}: {type(error).__name__}\n")


if __name__ == "__main__":
    main()
