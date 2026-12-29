# Handoff notes

## Status

The eight test cases in `docs/test-results.md` passed with Gemini, and both public traces are in `docs/langsmith-traces.md`.

## What is left for you

The repository is private, so give reviewers access or make it public before submitting. `.env` is ignored by Git, so your keys stay private. The outline below is useful if you want to record the demo in your own voice.

Keys come from <https://aistudio.google.com/apikey> and <https://smith.langchain.com>. Gemini's free tier allows about 15 requests a minute. When that limit is hit, the app waits and retries, so a busy moment can pause for up to a minute.

## Three-minute demo outline

Before recording, run `python -m repair_agent web` and click **Reset demo**.

| Time | Show | Say |
|---|---|---|
| 0:00–0:15 | `docs/flow.md` | Three agents confirm tomorrow's 10 repair visits. |
| 0:15–0:50 | Call Anita, press 1, ask "Is there a warranty?", then give details | The calling agent, the RAG answer and the detail agent. |
| 0:50–1:40 | Test cases 3, 6 and 7 | Mention where the other five results are. |
| 1:40–2:10 | **Run all 10 calls**; point at waitlist fills and the urgent case | Every decision has a one-line reason. |
| 2:10–2:35 | `db/schema.sql`, then `python -m repair_agent db` | The unique constraint, the SQL query and the Mongo query. |
| 2:35–2:50 | The two LangSmith traces | What success and failure look like. |
| 2:50–3:00 | `docs/integration-design.md` | How it would connect to a real platform. |

## Review cheat sheet

**Where is the LangGraph state and routing?**
`CallState` in `state.py`. `wait_for_customer` pauses the graph with `interrupt()` until the customer replies. Conditional edges in `graph.py` follow the `next` value each node sets.

**What does LangChain do here?**
In `brain.py` a `ChatPromptTemplate` is chained to Gemini with `with_structured_output`, so the model must return our Pydantic schema. The FAQ vectors sit in LangChain's `InMemoryVectorStore`.

**Why doesn't the decision agent use an LLM?**
The LLM does the fuzzy work of understanding language. Scheduling uses fixed rules so the same input always gives the same result and each reason is exact.

**What if the model misses a burning smell or an opt-out?**
`guards.py` checks for obvious phrases after the model. These checks work even when the model is down.

**How do you stop RAG from inventing answers?**
The model sees only the three closest passages and must cite one. An answer with no valid source is treated as unknown. General questions about the total repair cost are always sent to a person.

**How is double booking prevented?**
`UNIQUE (technician_id, visit_date, slot)` in PostgreSQL. A move and its waitlist fill happen in one transaction. `test_two_moves_racing_for_one_slot` proves it.

**Why is `final_schedule` filled before any call?**
It is the single record of which slots are taken. Bookings start there as `pending` and each decision updates the row.

**Who gets a freed slot?**
The waitlisted customer who has waited longest and accepts that time. Slots are filled as soon as they are freed.

**Why keep unconfirmed visits?**
Silence is not consent to cancel.

**Why hand off a vague time instead of guessing?**
A guess can send a technician to an empty house.

## Where to change things

- Mock customers: `data/mock_data.json`
- FAQ and prices: `data/knowledge_base.json` (in offline mode, also update `FAQ_KEYWORDS` in `offline.py`)
- Retry limits and time slots: `repair_agent/config.py` (slots also appear in `schemas.py`, `prompts.py` and `messages.py`)
- What the agent says: `repair_agent/messages.py`
- Scripted calls: `repair_agent/scenarios.py`
