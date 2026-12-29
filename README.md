# Repair Visit Calling Agent

An AI assistant that "calls" customers the day before a home appliance repair. It asks whether they still want the visit, collects a few details and builds the technicians' schedule for the next day.

This is a text simulation built for the Shramii AI/ML intern assignment. All 10 visits, 3 technicians and 4 waitlisted customers are made up. No real phone calls are placed.

**Documents:** [Flow diagram](docs/flow.md) · [Integration design](docs/integration-design.md) · [Test results](docs/test-results.md) · [LangSmith traces](docs/langsmith-traces.md) · [Training samples](data/finetune_examples.jsonl) · [Handoff and review notes](HANDOFF.md)

## What it does

Three agents work on each call, one after another.

1. **Calling agent** asks: *"Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule."* It saves every response, including silence and wrong keys. Customers can also reply in words.
2. **Detail agent** asks people who confirm or reschedule three things: what is wrong with the appliance, a nearby landmark and their preferred time. It understands English, Hindi and Hinglish and turns the reply into JSON.
3. **Decision agent** updates the schedule. It gives freed slots to the waiting list, sends unclear or urgent cases to a person and writes a one-line reason for every choice.

```mermaid
flowchart LR
    A["Calling agent"] -->|"confirm or reschedule"| B["Detail agent"]
    A -->|"cancel or no answer"| C["Decision agent"]
    B -->|"question"| D["FAQ search"]
    D -->|"answered"| B
    D -->|"unknown"| C
    B --> C
    C -->|"clear"| E["Schedule updated"]
    C -->|"unclear or urgent"| F["Human handoff"]
```

## Tools used

| Tool | Job |
|---|---|
| LangGraph | Connects the agents and decides which one runs next |
| LangChain + Google Gemini | Reads replies and returns structured JSON |
| RAG | Answers customer questions from a short FAQ and price list |
| LangSmith | Records what happened during each run |
| PostgreSQL and MongoDB | Store the data |
| FastAPI | Serves the demo web page |

## How to run it

You need **Docker** and **Python 3.13**.

**1. Start the databases**

```
docker compose up -d --wait
```

**2. Install the Python packages**

```
python -m venv .venv
```

Then activate the environment with `.venv\Scripts\activate` on Windows or `source .venv/bin/activate` on macOS and Linux, and run:

```
pip install -r requirements.txt
```

**3. Add your keys**

Copy `.env.example` to `.env` and fill in `GOOGLE_API_KEY` and `LANGSMITH_API_KEY`.

Without a Gemini key the app runs in **offline mode**. That mode uses simple keyword rules. It is useful for trying the flow, but it only understands common phrases and does not translate Hindi into English.

**4. Open the demo**

```
python -m repair_agent web
```

Go to <http://127.0.0.1:8000>. Pick a customer, start the call and answer as if you were them.

## Other commands

| Command | What it does |
|---|---|
| `python -m repair_agent day` | Runs prepared calls for all 10 visits and prints the schedule |
| `python -m repair_agent list` | Lists the visits |
| `python -m repair_agent call 1` | Lets you answer call 1 in the terminal |
| `python -m repair_agent cases` | Runs the 8 test cases and saves `docs/test-results.md` |
| `python -m repair_agent db` | Shows the demo queries for both databases |
| `python -m repair_agent ask "Is there a warranty?"` | Asks the FAQ directly |
| `python -m repair_agent traces --share` | Records one successful and one failed LangSmith trace |
| `python -m repair_agent reset` | Starts the demo data over |

Add `--offline` before the command to skip Gemini, for example `python -m repair_agent --offline day`.

## Settings

| Variable | Meaning | Default |
|---|---|---|
| `GOOGLE_API_KEY` | Gemini API key | empty (offline mode) |
| `GEMINI_MODEL` | Chat model | `gemini-3.5-flash-lite` |
| `GEMINI_EMBEDDING_MODEL` | Model that turns FAQ text into vectors | `gemini-embedding-001` |
| `LANGSMITH_API_KEY` | LangSmith API key | empty (tracing off) |
| `LANGSMITH_TRACING` | Turns tracing on | `true` in `.env.example` |
| `LANGSMITH_PROJECT` | LangSmith project name | `shramii-repair-calls` in `.env.example` |
| `LANGSMITH_ENDPOINT` | Only needed if your LangSmith account is outside the default US region | `https://api.smith.langchain.com` |
| `DATABASE_URL` | Main PostgreSQL database | local Docker on port 5433 |
| `TEST_DATABASE_URL` | Separate database for tests | local `repair_test` |
| `MONGO_URL` | MongoDB address | local Docker on port 27018 |
| `MAX_MODEL_CALLS` | After this many Gemini calls, the app switches to offline mode | `0` (no limit) |

## How the eight test cases are handled

| # | Customer does this | The system does this |
|---|---|---|
| 1 | Presses 7 | Saves it as a wrong key and repeats the menu. After 3 invalid tries, a person takes over. |
| 2 | Does not answer | Tries once more, then keeps the visit as unconfirmed. |
| 3 | Presses 1, then says they won't be home | Drops the confirmation and asks: cancel or reschedule? No clear answer goes to a person. |
| 4 | "Come sometime after lunch, maybe" | Refuses to guess and sends it to a person. |
| 5 | Asks for a full slot | Offers free slots. If none suit, a person takes over. |
| 6 | Reports a burning smell | Gives safety advice and raises an urgent handoff. |
| 7 | "How much will the repair cost?" | Says it doesn't know and sends it to a person. |
| 8 | "Do not call me again" | Apologises, ends the call and never calls that customer again. |

The full conversations are in [docs/test-results.md](docs/test-results.md).

## A few choices worth knowing

- **Fixed rules make the schedule.** AI is used to understand language. Booking follows plain rules in code, so it behaves the same way every time.
- **Each technician has four two-hour slots** between 9 AM and 5 PM. Two of the twelve start empty.
- **Freed slots are filled straight away** by the waitlisted customer who has waited longest and accepts that time.
- **While a case waits for a person,** the original slot stays on hold.
- **A confirmed customer who skips the time** keeps their booked time. Other missing details are asked for once more.
- **Obvious danger and opt-out phrases** are also caught by fixed checks, in case the AI misses them.
- **If the AI service fails,** the call goes to a person.

## Answering questions with RAG

[`data/knowledge_base.json`](data/knowledge_base.json) holds ten short FAQ and price entries. For each question the app finds the three closest entries and asks Gemini to answer using only those. If the answer isn't there, the customer is told so and a person follows up. The price list covers fixed charges like the visit fee and leaves out the total cost of a repair.

## LangSmith traces

[docs/langsmith-traces.md](docs/langsmith-traces.md) links to one successful and one failed run. The failed one deliberately uses a model name that does not exist.

## Why two databases

**PostgreSQL** stores customers, visits, technicians, the waiting list, call responses and the final schedule. This data has a fixed shape and clear links: a visit belongs to one customer and one technician. PostgreSQL also applies several changes together, so moving a visit and refilling its old slot either both happen or neither does. Most importantly, the database itself blocks double booking:

```sql
CONSTRAINT one_visit_per_technician_slot UNIQUE (technician_id, visit_date, slot)
```

**MongoDB** stores call transcripts, the extracted JSON and agent decision logs. These vary from call to call. One transcript has two lines and another has ten, and only some decisions carry handoff notes. A document store keeps each one as it is, and new fields can be added without changing tables.

On the hosted demo there is no separate database page. PostgreSQL and MongoDB run inside the same Render service, and the schedule on the page is what PostgreSQL currently holds. Data resets when that service restarts. On your own computer, the databases are the Docker containers started by `docker compose`.

### Try the queries

The tables are defined in [`db/schema.sql`](db/schema.sql). Run `python -m repair_agent day` first, then `python -m repair_agent db`, or query the databases yourself:

```
# PostgreSQL: tomorrow's schedule by technician (open the shell, then paste db/schedule_by_technician.sql)
docker compose exec postgres psql -U repair -d repair

# MongoDB
docker compose exec mongo mongosh repair
```

```js
db.extracted_details.findOne()                   // one saved document
db.decision_logs.find({ sent_to_human: true })   // cases sent to a human
```

## Tests

```
python -m pytest -q
```

The 28 tests use the offline rules and a separate test database, so they cost nothing and leave the demo alone. use the offline rules and a separate test database, so they cost nothing and leave the demo alone.

## Deploying to Render

`Dockerfile` packs the app with its own PostgreSQL and MongoDB, and [`render.yaml`](render.yaml) sets up a free web service. In Render, create a new Blueprint from this repository and paste in your `GOOGLE_API_KEY`.

This hosted copy is only for demos:

- Data resets whenever the service restarts. Free services sleep after 15 minutes idle and take about a minute to wake up.
- Everyone with the link shares the same schedule.
- After 400 Gemini calls the app switches to offline mode. The count starts over on each restart.

## Project layout

```
repair_agent/
  agents.py      the three agents and the human handoff
  graph.py       how the LangGraph steps connect
  state.py       what is remembered during a call
  brain.py       LangChain calls to Gemini
  prompts.py     instructions for the model
  schemas.py     the JSON format
  rag.py         FAQ search
  guards.py      safety and opt-out checks
  db.py, logs.py PostgreSQL and MongoDB access
  scenarios.py   prepared conversations
  web.py         backend for the demo page
data/            mock data, FAQ, training samples
db/              table schema and the demo SQL query
deploy/          startup script for the hosted container
docs/            diagrams, design and results
tests/           automated tests
```

## Limits

- Replies are typed. There is no speech or real telephony.
- Rescheduling only covers tomorrow, and any technician can fix any appliance.
- Waitlisted customers are assigned directly without a confirmation call.
- Calls in progress are kept in memory, so restarting the server drops them.
- Demo data resets automatically when it no longer matches tomorrow's date.
