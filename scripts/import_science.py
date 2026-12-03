"""Import a reviewed scientific-data snapshot into the selected local workspace."""

import argparse
import json
from pathlib import Path

from backend.scientific_data import ScientificCatalogue


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("--workspace", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = ScientificCatalogue(args.workspace).ingest(args.snapshot.read_bytes())
    except (ValueError, OSError) as error:
        parser.error(str(error))
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
