"""Reproduce SIM scoring from an archived task without contacting a model."""

import argparse
import json
import sqlite3
from pathlib import Path

from backend.config import Settings
from backend.replay import read_archived_task, replay_task


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task_id")
    parser.add_argument("--workspace", type=Path, default=None)
    args = parser.parse_args()
    workspace = args.workspace or Settings().workspace
    try:
        task = read_archived_task(workspace, args.task_id)
        result = replay_task(task) if task else None
    except sqlite3.Error:
        parser.error("Cannot read tasks from this workspace database")
    except (KeyError, TypeError, ValueError):
        parser.error("The saved task contains an invalid scoring snapshot")
    if not task:
        parser.error("Task not found in this workspace")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["status"] == "verified" else 1


if __name__ == "__main__":
    raise SystemExit(main())
