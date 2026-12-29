"""Records one successful and one failed trace in LangSmith and writes their links."""

import os
import time

from langchain_core.tracers.langchain import wait_for_all_tracers
from langsmith import Client, trace, tracing_context

from .config import ROOT, sandbox_settings
from .scenarios import HAPPY_PATH
from .service import RepairService


def traced_call(client, name, settings, replies, expect_failure=False):
    svc = RepairService(settings)
    svc.reset()
    run = None
    try:
        with tracing_context(enabled=True, client=client):
            with trace(name, client=client, inputs={"visit_id": 1, "replies": replies}) as run:
                call = svc.run_script(1, replies)
                decision = call["decisions"][0]
                if decision["action"] != "confirmed":
                    raise RuntimeError(f"Expected a confirmed visit. Got: {decision['reason']}")
                run.end(outputs={"decisions": call["decisions"]})
    except Exception as err:  # the trace above is already marked as failed
        if not expect_failure:
            raise
        print(f"'{name}' failed as intended: {type(err).__name__}")
    else:
        if expect_failure:
            raise RuntimeError("The failure run unexpectedly succeeded.")
    finally:
        svc.close()
    return run.id


def link_for(client, run_id, share):
    for _ in range(15):  # LangSmith needs a few seconds to store a new trace
        try:
            run = client.read_run(run_id)
            break
        except Exception:
            time.sleep(3)
    else:
        raise RuntimeError(f"Trace {run_id} was sent but could not be read back. Check the LangSmith dashboard.")
    return client.share_run(run_id) if share else client.get_run_url(run=run)


def record_traces(share=False):
    good = sandbox_settings(fail_fast=True)
    if not os.getenv("LANGSMITH_API_KEY") or not good.use_gemini:
        raise SystemExit("Put both GOOGLE_API_KEY and LANGSMITH_API_KEY in .env first.")
    bad = sandbox_settings(fail_fast=True, model="gemini-model-that-does-not-exist")
    client = Client()
    ok_run = traced_call(client, "repair-call-success", good, HAPPY_PATH)
    bad_run = traced_call(client, "repair-call-failure", bad, HAPPY_PATH, expect_failure=True)
    wait_for_all_tracers()
    client.flush()
    ok_url, bad_url = link_for(client, ok_run, share), link_for(client, bad_run, share)
    kind = "public share links" if share else "private links (run again with --share for public links)"
    (ROOT / "docs" / "langsmith-traces.md").write_text(
        f"# LangSmith traces\n\nThese are {kind}.\n\n"
        f"- **Successful run:** {ok_url}  \n  The customer confirms, gives details and asks about the warranty.\n"
        f"- **Failed run:** {bad_url}  \n  The same call with a model name that does not exist, so the Gemini "
        "request fails. In normal use this error is caught and the call goes to a human.\n",
        encoding="utf-8")
    print(f"Success: {ok_url}\nFailure: {bad_url}\nSaved to docs/langsmith-traces.md")
