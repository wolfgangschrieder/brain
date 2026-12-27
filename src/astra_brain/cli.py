"""Small operational CLI for the MNEMOSYNE v0.2."""
from __future__ import annotations

import argparse
import json
import os
import sys

from .cognition import CognitiveCycle
from .intelligence import IntelligenceError, LMStudioAdapter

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
    chat = cmds.add_parser("chat", help="Persistent local conversation")
    chat.add_argument("--model", default=os.environ.get("ASTRA_MODEL", "qwen3-8b"))
    chat.add_argument("--url", default=os.environ.get("ASTRA_LM_URL", "http://localhost:1234/v1"))
    chat.add_argument("--domain", default="personal")
    chat.add_argument("--timeout", type=float, default=120)
    chat.add_argument("--no-extract", action="store_true", help="Archive chat but do not extract memories")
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
    elif args.cmd == "chat":
        try:
            adapter = LMStudioAdapter(args.url, args.model, args.timeout)
        except ValueError as exc:
            p.error(str(exc))
        cycle = CognitiveCycle(store, adapter, args.domain, not args.no_extract)
        print(f"ASTRA BRAIN v0.2 | {args.model} | {store.path.resolve()} | {args.domain}")
        print("Локальный архив включён. Не вводите секреты. /exit — выход, /search СЛОВО — память.")
        while True:
            try:
                line = input("Вы: ").strip()
                if line in {"/exit", "/quit"}:
                    break
                if not line:
                    continue
                if line.startswith("/search "):
                    print(json.dumps(store.search(line[8:], domain=args.domain), ensure_ascii=False, indent=2))
                    continue
                result = cycle.turn(line)
                print("ASTRA:", result.answer)
                if result.memory_ids:
                    print(f"[Новых непроверенных воспоминаний: {len(result.memory_ids)}]")
                if result.extraction_warning:
                    print(result.extraction_warning, file=sys.stderr)
            except (EOFError, KeyboardInterrupt):
                print("\nВыход.")
                break
            except (IntelligenceError, ValueError) as exc:
                print(f"Ошибка: {exc}", file=sys.stderr)
    elif args.cmd == "search":
        print(json.dumps(store.search(args.query, domain=args.domain, limit=args.limit),
                         ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
