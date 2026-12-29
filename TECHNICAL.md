# Technical explanation

This note explains the approach, the call flow, and where each piece of data lives. Setup and commands are in [README.md](README.md).

## Approach

A confirmation call has two different jobs.

The first job is reading what the customer said. People press keys, stay silent, or reply in English, Hindi, or Hinglish. A language model is useful here. In this project that model is Google Gemini, called through LangChain. With no API key, keyword rules do the same job for common phrases.

The second job is deciding the schedule. That decision must be the same every time, and every choice needs a clear reason. The decision agent uses fixed rules. It reads the structured result of the call and updates PostgreSQL.

The model returns JSON. The graph and the scheduling rules decide the booking.

```mermaid
flowchart LR
    Reply["Customer reply"] --> Kind{Key, silence, or words?}
    Kind -->|key or silence| Rules["Fixed call and schedule rules"]
    Kind -->|spoken words| Read["Model or keyword rules"]
    Read --> JSON["Structured JSON"]
    JSON --> Rules
    Rules --> PG[(PostgreSQL schedule)]
    Rules --> Human["Human handoff when the case is unclear or urgent"]
```

Three checks sit around the model:

- Obvious safety and opt-out phrases are applied after the model, so a missed phrase still counts.
- FAQ answers must come from the retrieved passages and must cite one of them.
- If the model fails, the call goes to a person. A safety phrase or an opt-out is still honoured from the keyword checks.

## What one call does

Tomorrow has four two-hour slots from 9 AM to 5 PM. Three technicians give twelve slots. Ten visits are booked, so two slots start empty. Four customers are on the waiting list.

For each booked visit the system:

1. Greets the customer and offers the menu: 1 confirm, 2 cancel, 3 reschedule.
2. Saves every answer, including a wrong key and silence.
3. If the customer confirms or reschedules, asks for the appliance problem, a landmark, and the preferred time.
4. Answers a service question from the FAQ when the FAQ contains the answer.
5. Writes the visit outcome, fills a freed slot from the waiting list when that is allowed, and saves a one-line reason.

```mermaid
sequenceDiagram
    participant Page as Demo page
    participant Graph as LangGraph
    participant Model as Gemini
    participant PG as PostgreSQL
    participant Mongo as MongoDB

    Page->>Graph: Start call
    Graph->>PG: Read the visit
    Graph-->>Page: Greeting and menu
    Page->>Graph: Customer reply
    alt Spoken reply
        Graph->>Model: Turn the reply into JSON
        Model-->>Graph: Intent, details, question
        Graph->>Mongo: Save the extracted JSON
    else Key press or silence
        Graph->>Graph: Use the fixed menu rules
    end
    Graph->>PG: Save the response
    Graph->>Mongo: Save the transcript
    Graph-->>Page: Next question, or the result
    opt Call finished
        Graph->>PG: Update the schedule
        Graph->>Mongo: Save the decision
    end
```

## Call flow

One LangGraph run is one customer call. The graph pauses at `wait_for_customer` until the page or the terminal sends the next reply. Each node sets `next`, and the conditional edges follow that value.

```mermaid
flowchart TD
    Start["start_call"] -->|customer is on the do-not-call list| EndNode([End])
    Start -->|greet and show the menu| Wait{{wait_for_customer}}

    Wait -->|menu stage| CallAgent["Calling agent"]
    Wait -->|details, clarify, or offer stage| DetailAgent["Detail agent"]

    CallAgent -->|retry after silence, wrong key, or confirm or reschedule| Wait
    CallAgent -->|customer asked a question| FAQ["FAQ lookup"]
    CallAgent -->|cancel, opt-out, second silence, or three invalid tries| Decide["Decision agent"]

    DetailAgent -->|ask again, clarify, or offer another slot| Wait
    DetailAgent -->|customer asked a question| FAQ
    DetailAgent -->|details complete, cancel, vague time, or urgent| Decide

    FAQ -->|answer found| Wait
    FAQ -->|answer unknown| Decide

    Decide -->|confirmed, moved, cancelled, or unconfirmed| EndNode
    Decide -->|unclear or urgent| Handoff["Human handoff"]
    Handoff --> EndNode
```

If Gemini fails inside the calling agent, the detail agent, or the FAQ lookup, the graph hands the call to a person.

The shared call state is `CallState` in [`repair_agent/state.py`](repair_agent/state.py). It holds the visit, the conversation stage, the attempt counts, the transcript, the details collected so far, the FAQ results, and the final decision. The graph wiring is in [`repair_agent/graph.py`](repair_agent/graph.py).

## The three agents

### Calling agent

The calling agent handles the menu.

| Input | Result |
|---|---|
| `1`, `2`, or `3` | Confirm, cancel, or reschedule |
| Another key | Save a wrong key. After three invalid tries, hand off. |
| Silence | Try once more. A second silence keeps the visit unconfirmed. |
| Spoken reply | The model returns an intent. Confirm and reschedule continue to the detail agent. |
| "I will not be home" | The earlier confirmation is dropped. The customer is asked to cancel or reschedule. |
| Opt-out | The customer is added to the do-not-call list and the call ends. |

A spoken reply that cannot be used counts the same way as a wrong key.

### Detail agent

The detail agent collects three fields: `appliance_problem`, `landmark`, and `preferred_slot`.

- A confirmed customer who skips the time keeps the booked slot. Other missing fields are asked once more. A second miss goes to a person.
- A clear time that matches one of the four slots is accepted. A hesitant time such as "sometime after lunch, maybe" is unclear and goes to a person.
- If the requested slot is full, the customer is offered the slots that still have a free technician. Turning those down, or staying silent, keeps the original slot on hold.
- A burning smell, smoke, sparks, fire, shock, or a gas leak is urgent. The customer hears safety advice and a person takes the case immediately.

### Decision agent

The decision agent applies the outcome. It does not call the model.

```mermaid
flowchart TD
    Outcome["Call outcome"] --> Kind{What was decided?}

    Kind -->|confirm| Confirm["Keep the booked slot as confirmed"]
    Kind -->|move to a free slot| Move["Move the visit, preferring the same technician"]
    Kind -->|cancel| Cancel["Free the slot"]
    Kind -->|no answer| Keep["Keep the slot as unconfirmed"]
    Kind -->|opt-out| Opt["Mark do-not-call and leave the slot unconfirmed"]
    Kind -->|unclear or urgent| Hold["Keep the original slot on hold and open a handoff"]

    Move --> Free["Freed slot"]
    Cancel --> Free
    Free --> Waitlist{"A waiting customer accepts this time?"}
    Waitlist -->|yes| Assign["Assign the customer who has waited longest"]
    Waitlist -->|no| Empty["Leave the slot free"]
```

While a case is on hold, the original slot stays occupied. A freed slot is offered at once to the waitlisted customer who has waited longest and accepts that time, or accepts any time. That customer is assigned directly.

Every schedule change that frees a slot and fills it runs in one PostgreSQL transaction. PostgreSQL also refuses two bookings for the same technician, date, and slot:

```sql
CONSTRAINT one_visit_per_technician_slot UNIQUE (technician_id, visit_date, slot)
```

## How a reply is read

Spoken text is turned into this JSON. Content fields are stored in English.

```json
{
  "language": "hinglish",
  "intent": "give_details",
  "appliance_problem": "Television has no sound",
  "landmark": "Near the bus stand",
  "preferred_slot": "15:00-17:00",
  "time_mentioned": "3 se 5 baje",
  "time_is_unclear": false,
  "is_urgent": false,
  "urgency_reason": null,
  "question": null
}
```

The allowed intents are `confirm`, `cancel`, `reschedule`, `unavailable`, `give_details`, `question`, `do_not_call`, `talk_to_human`, and `unclear`. The schema is in [`repair_agent/schemas.py`](repair_agent/schemas.py). The prompt is in [`repair_agent/prompts.py`](repair_agent/prompts.py).

Ten labeled examples of this JSON are in [`data/finetune_examples.jsonl`](data/finetune_examples.jsonl). They show the expected reading of English, Hindi, and Hinglish replies. A test checks that each example matches the schema. The live call path uses the prompt and this schema.

## FAQ answers

[`data/knowledge_base.json`](data/knowledge_base.json) holds ten short FAQ and price entries. For a question, the app retrieves the three closest entries. With Gemini, retrieval uses embeddings. In keyword mode, retrieval uses the keyword lists in [`repair_agent/offline.py`](repair_agent/offline.py).

```mermaid
flowchart TD
    Question["Customer question"] --> Cost{"Open question about the total repair cost?"}
    Cost -->|yes| Unknown["Treat as unknown and hand off"]
    Cost -->|no| Retrieve["Retrieve the three closest FAQ entries"]
    Retrieve --> Answer["Ask for an answer that uses only those entries"]
    Answer --> Cite{"Answer cites one retrieved entry?"}
    Cite -->|yes| Speak["Tell the customer and continue the call"]
    Cite -->|no| Unknown
```

The price list covers fixed charges such as the visit fee, AC servicing, and installation. The total cost of a repair is unknown before inspection, so that question is handed to a person.

## Where the data lives

PostgreSQL stores records with a fixed shape and clear links. MongoDB stores conversation records whose length changes from call to call.

```mermaid
erDiagram
    customers ||--o{ visits : books
    technicians ||--o{ visits : assigned
    time_slots ||--o{ visits : uses
    visits ||--o{ call_responses : records
    visits ||--o| final_schedule : occupies
    waitlist ||--o| final_schedule : fills
    customers ||--o{ waitlist : waits
    customers ||--o{ final_schedule : appears
    technicians ||--o{ final_schedule : works
    time_slots ||--o{ final_schedule : slot
```

| Store | What it holds |
|---|---|
| PostgreSQL `customers` | Name, phone, address, do-not-call flag |
| PostgreSQL `technicians` | The three technicians |
| PostgreSQL `visits` | The original booking and its current status |
| PostgreSQL `waitlist` | Customers waiting for a slot |
| PostgreSQL `call_responses` | Every key, silence, and spoken answer |
| PostgreSQL `final_schedule` | Who actually occupies each technician slot, and why |
| MongoDB `call_transcripts` | The full conversation |
| MongoDB `extracted_details` | The JSON read from each spoken reply |
| MongoDB `decision_logs` | Each decision, its reason, and any human handoff |

`final_schedule` is filled when the mock day is loaded. Each booked visit starts as `pending`. Later decisions update that row, delete it on cancel, or replace the customer when the waiting list fills the slot. A schedule row belongs to either a visit or a waitlist entry.

Visit status is one of `booked`, `confirmed`, `rescheduled`, `cancelled`, `unconfirmed`, or `on_hold`. Schedule status is one of `pending`, `confirmed`, `rescheduled`, `unconfirmed`, `on_hold`, or `from_waitlist`.

The schema is in [`db/schema.sql`](db/schema.sql). Database access is in [`repair_agent/db.py`](repair_agent/db.py) and [`repair_agent/logs.py`](repair_agent/logs.py).

## Inspect the databases

Run `python -m repair_agent day` first.

PostgreSQL schedule, grouped by technician:

```text
docker compose exec postgres psql -U repair -d repair
```

```sql
-- also available as db/schedule_by_technician.sql
SELECT t.name AS technician,
       s.label AS time_slot,
       c.name AS customer,
       f.appliance,
       f.status,
       f.reason
FROM final_schedule f
JOIN technicians t ON t.id = f.technician_id
JOIN customers c   ON c.id = f.customer_id
JOIN time_slots s  ON s.code = f.slot
WHERE f.visit_date = CURRENT_DATE + 1
ORDER BY t.id, s.start_time;
```

MongoDB:

```text
docker compose exec mongo mongosh repair
```

```js
db.extracted_details.findOne()
db.decision_logs.find({ sent_to_human: true })
db.call_transcripts.findOne()
```

`python -m repair_agent db` prints the same schedule and sample documents.

On the hosted demo, these databases run inside the Render container. The page and [`/api/overview`](https://repair-call-agent.onrender.com/api/overview) show the live PostgreSQL state. After a call, `/api/visits/1/last-call` returns that visit's saved transcript and decisions.

## Demo page and API

[`repair_agent/web.py`](repair_agent/web.py) serves the page and these routes:

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/` | Demo page |
| `GET` | `/health` | Health check |
| `GET` | `/api/overview` | Visits, schedule, waiting list, decisions |
| `POST` | `/api/reset` | Reload the mock day |
| `POST` | `/api/run-day` | Reset, then play all 10 prepared calls |
| `POST` | `/api/calls` | Start a call. Body: `{"visit_id": 1}` |
| `POST` | `/api/calls/{call_id}/reply` | Send a reply. Body: `{"text": "1"}`. `null` means silence. |
| `GET` | `/api/visits/{visit_id}/last-call` | Saved transcript for a finished call |
| `POST` | `/api/cases/{case_id}` | Run one test case on the separate test databases |

A visit can be called once. After that, the saved call is shown and a new start returns an error until the demo is reset. Test cases use `repair_test`, so they leave the demo schedule unchanged.

## Failure handling

| Situation | What the system does |
|---|---|
| Wrong key | Repeat the menu. Hand off after three invalid tries. |
| No answer | Call once more, then keep the visit unconfirmed. |
| Vague time | Hand off and keep the original slot on hold. |
| Requested slot is full | Offer free slots. Hand off if none are accepted. |
| Slot taken while the customer is choosing | The unique constraint rejects the second booking. The call is handed off if the move cannot be saved. |
| Safety report | Give safety advice and open a high-priority handoff. |
| Question missing from the FAQ | Say the answer is unknown and hand off. |
| Opt-out | Stop, and never start another call for that customer. |
| Gemini error | Hand off. Safety and opt-out checks still run on the raw text. |
| Gemini rate limit | Wait for the retry time Google returns, then try again. |
| Gemini call cap reached | Switch that process to keyword mode. |

LangSmith records the model calls when `LANGSMITH_API_KEY` is set. One successful run and one failed run are linked in [docs/langsmith-traces.md](docs/langsmith-traces.md).

## Limits of this design

- The graph checkpoint is in memory. A finished call is saved in MongoDB. A call that is still waiting is lost if the process restarts.
- The hosted databases live in the container filesystem and reset with the service.
- Keyword mode covers the demo phrases. Open conversation needs Gemini.
- The demo owns its own mock bookings and types the conversation.
- How this agent would connect to a booking platform is described in [docs/integration-design.md](docs/integration-design.md).
