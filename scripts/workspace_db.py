"""Back up a stopped MicroSynDesign workspace or restore to a new directory."""
import argparse
import sys
from pathlib import Path

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.database import copy_workspace, workspace_lock


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=["backup", "restore"])
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    if not args.source.is_dir():
        parser.error("Source directory does not exist")
    with workspace_lock(args.source):
        copy_workspace(args.source, args.destination, restore=args.operation == "restore")
    print(args.destination.resolve())


if __name__ == "__main__":
    main()
