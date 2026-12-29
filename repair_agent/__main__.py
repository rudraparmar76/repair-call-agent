"""Command line: python -m repair_agent <command>"""

import argparse
import json
import sys

from .config import ROOT, SLOTS, Settings
from .logs import HUMAN_HANDOFF_QUERY
from .scenarios import DAY_SCRIPT


def show_turns(turns):
    for t in turns:
        print(f"  {t['speaker']:>8}: {t['text']}")


def show_schedule(svc):
    print("\nTomorrow's schedule")
    current = None
    for row in svc.db.schedule():
        if row["technician"] != current:
            current = row["technician"]
            print(f"\n{current}")
        print(f"  {row['time_slot']:<14} {row['customer']:<15} {row['status']:<14} {row['reason']}")


def cmd_reset(svc, args):
    svc.reset()
    print("Demo data reset.")


def cmd_day(svc, args):
    svc.reset()
    for visit_id, replies in DAY_SCRIPT.items():
        call = svc.run_script(visit_id, replies)
        print(f"\n--- Call {visit_id}: {call['visit']['name']} ---")
        show_turns(call["turns"])
        for d in call["decisions"]:
            print(f"  decision: {d['action']}: {d['reason']}")
    show_schedule(svc)


def cmd_call(svc, args):
    call = svc.start(args.visit)
    shown = 0
    while True:
        show_turns(call["turns"][shown:])
        shown = len(call["turns"])
        if not call["waiting"]:
            break
        text = input("       you (Enter = silence): ")
        shown += 1
        call = svc.reply(call["call_id"], text)
    for d in call["decisions"]:
        print(f"  decision: {d['action']}: {d['reason']}")


def cmd_list(svc, args):
    for v in svc.db.visits():
        print(f"{v['id']:>3}  {v['name']:<15} {v['appliance']:<16} {SLOTS[v['slot']]:<14} {v['status']}")


def cmd_ask(svc, args):
    print(json.dumps(svc.svc.kb.ask(args.question, "english"), ensure_ascii=False, indent=2))


def cmd_db(svc, args):
    print("=== PostgreSQL: tomorrow's schedule ===\n")
    print((ROOT / "db" / "schedule_by_technician.sql").read_text(encoding="utf-8"))
    show_schedule(svc)
    logs = svc.logs.db
    doc = logs.extracted_details.find_one({}) or logs.call_transcripts.find_one({})
    dump = lambda x: json.dumps(x, ensure_ascii=False, indent=2, default=str)  # noqa: E731
    print("\n=== MongoDB: one saved document ===\n")
    print(dump(doc) if doc else "Empty. Run `python -m repair_agent day` first.")
    print(f"\n=== MongoDB: db.decision_logs.find({json.dumps(HUMAN_HANDOFF_QUERY)}) ===\n")
    cases = [{k: d[k] for k in ("customer", "priority", "reason")} for d in svc.logs.human_cases()]
    print(dump(cases))


def main():
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(prog="python -m repair_agent", description="Repair visit confirmation agents")
    p.add_argument("--offline", action="store_true", help="use keyword rules instead of Gemini")
    sub = p.add_subparsers(dest="cmd", required=True)
    cmds = {"reset": (cmd_reset, "reload the mock data"), "list": (cmd_list, "list visits"),
            "call": (cmd_call, "take one call yourself in the terminal"),
            "day": (cmd_day, "reset, then run scripted calls for all 10 visits"),
            "ask": (cmd_ask, "ask the FAQ knowledge base a question"),
            "db": (cmd_db, "show the demo queries for both databases")}
    for name, (_, help_text) in cmds.items():
        s = sub.add_parser(name, help=help_text)
        if name == "call":
            s.add_argument("visit", type=int, nargs="?", default=1)
        if name == "ask":
            s.add_argument("question")
    sub.add_parser("cases", help="run the 8 test cases and write docs/test-results.md")
    sub.add_parser("traces", help="record two LangSmith traces").add_argument(
        "--share", action="store_true", help="create public links")
    sub.add_parser("web", help="start the demo web page").add_argument("--port", type=int, default=8000)
    args = p.parse_args()

    if args.cmd == "cases":
        from .report import run_cases
        sys.exit(0 if run_cases(args.offline) else 1)
    if args.cmd == "traces":
        from .traces import record_traces
        return record_traces(args.share)
    if args.cmd == "web":
        import uvicorn
        from .web import create_app
        print(f"Open http://127.0.0.1:{args.port}")
        return uvicorn.run(create_app(Settings(offline=args.offline)), host="127.0.0.1", port=args.port)

    from .service import CallError, RepairService
    svc = RepairService(Settings(offline=args.offline))
    print(f"Engine: {svc.brain.name}\n")
    try:
        cmds[args.cmd][0](svc, args)
    except CallError as err:
        sys.exit(str(err))
    finally:
        svc.close()


if __name__ == "__main__":
    main()
