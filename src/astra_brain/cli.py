"""Small operational CLI for the MNEMOSYNE v0.1 foundation."""
from __future__ import annotations

import argparse
import json

from .memory import CATEGORIES, MemoryStore


def main() -> None:
    p = argparse.ArgumentParser(prog="astra-brain")
    p.add_argument("--db", help="SQLite database path; overrides ASTRA_DB_PATH")
    cmds = p.add_subparsers(dest="cmd", required=True)
    cmds.add_parser("init")
    ev = cmds.add_parser("event")
    ev.add_argument("content")
    ev.add_argument("--source", required=True)
    ev.add_argument("--domain", default="personal")
    rem = cmds.add_parser("remember")
    rem.add_argument("text")
    rem.add_argument("--type", choices=sorted(CATEGORIES), default="semantic")
    rem.add_argument("--source", required=True, help="Event source; creates linked source event")
    rem.add_argument("--domain", default="personal")
    sea = cmds.add_parser("search")
    sea.add_argument("query")
    sea.add_argument("--domain", default="personal")
    sea.add_argument("--limit", type=int, default=10)
    args = p.parse_args()
    store = MemoryStore(args.db)
    store.initialize()
    if args.cmd == "init":
        print(f"Initialized: {store.path}")
    elif args.cmd == "event":
        print(store.record_event(args.content, source=args.source, domain=args.domain))
    elif args.cmd == "remember":
        event_id = store.record_event(args.text, source=args.source, domain=args.domain)
        mid = store.remember(
            args.text, category=args.type, domain=args.domain, event_ids=(event_id,),
            evidence_state="owner_confirmed" if args.source == "owner" else "unverified",
        )
        print(json.dumps({"memory_id": mid, "event_id": event_id}, ensure_ascii=False))
    elif args.cmd == "search":
        print(json.dumps(store.search(args.query, domain=args.domain, limit=args.limit),
                         ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
