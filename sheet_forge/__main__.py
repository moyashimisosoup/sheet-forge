"""CLI only, synthetic fixtures only until security acceptance."""
import argparse
import json
from pathlib import Path
from .core import save_candidate
from .studio import load_project, build

def main():
    p = argparse.ArgumentParser(description="Sheet Forge prototype (synthetic fixtures only)")
    sub = p.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("inspect")
    i.add_argument("source", type=Path)
    g = sub.add_parser("generate")
    g.add_argument("source", type=Path)
    g.add_argument("destination", type=Path)
    g.add_argument("--rows", type=int, default=10)
    args = p.parse_args()
    try:
        project = load_project(args.source)
        if args.cmd == "inspect":
            print(json.dumps(project.schema(), ensure_ascii=True, indent=2))
        else:
            raw, _ = build(project,args.rows,preserve_coordinates=True)
            save_candidate(raw,args.destination)
            print("Candidate saved. Human review required. Not approved for real data.")
        return 0
    except Exception:
        print("Operation stopped. Check format, limits and destination. No source details logged.")
        return 1

if __name__ == "__main__":
    raise SystemExit(main())
