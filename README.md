# Ghar Repair

Day-before confirmation calls for home appliance repair visits. The system talks to each customer, collects the visit details, and writes the next day's technician schedule.

This repository is a text simulation. The ten visits, three technicians, and four waitlisted customers are mock data. Replies are typed. No phone call is placed.

**Live demo:** [https://repair-call-agent.onrender.com](https://repair-call-agent.onrender.com)  
**How it works:** [TECHNICAL.md](TECHNICAL.md)  
**Integration design:** [docs/integration-design.md](docs/integration-design.md)  
**Saved results:** [test conversations](docs/test-results.md) · [LangSmith traces](docs/langsmith-traces.md)

## Demo video

Three-minute walkthrough of the confirmation calls, the schedule, and the saved records.

https://github.com/user-attachments/assets/cdc843f2-5e2d-4282-80b5-59cc62c34b68

The same recording is in the repository at [docs/ghar-repair-demo.mp4](docs/ghar-repair-demo.mp4).

## Approach

The model reads the customer's language. Fixed rules in code write the schedule.

1. The **calling agent** asks the customer to confirm, cancel, or reschedule tomorrow's visit.
2. The **detail agent** collects the appliance problem, a nearby landmark, and the preferred time. Replies may be in English, Hindi, or Hinglish.
3. The **decision agent** updates the schedule with plain rules and writes a one-line reason for every choice.

Unclear timing, a full slot with no agreed alternative, a safety report, or an unanswered question goes to a person. The original slot stays on hold until then. Silence keeps the visit booked as unconfirmed.

The full flow, data model, and diagrams are in [TECHNICAL.md](TECHNICAL.md).

## What the demo covers

| Customer does this | The system does this |
|---|---|
| Presses 7 | Saves a wrong key and repeats the menu. After three invalid tries, a person takes over. |
| Does not answer | Tries once more, then keeps the visit as unconfirmed. |
| Presses 1, then says they will not be home | Asks whether to cancel or reschedule. An unclear reply goes to a person. |
| Says "Come sometime after lunch, maybe" | Sends the case to a person. |
| Asks for a slot that is already full | Offers free slots. If none suit, a person takes over. |
| Reports a burning smell | Gives safety advice and raises an urgent handoff. |
| Asks how much the repair will cost | Says the answer is unknown and sends the case to a person. |
| Says "Do not call me again" | Ends the call and adds the customer to the do-not-call list. |

The recorded conversations are in [docs/test-results.md](docs/test-results.md).

## Run it locally

You need Docker and Python 3.13.

**1. Start the databases**

```text
docker compose up -d --wait
```

PostgreSQL listens on `127.0.0.1:5433`. MongoDB listens on `127.0.0.1:27018`.

**2. Install the packages**

```text
python -m venv .venv
```

Activate the environment with `.venv\Scripts\activate` on Windows, or `source .venv/bin/activate` on macOS and Linux. Then:

```text
pip install -r requirements.txt
```

**3. Add keys if you want Gemini**

Copy `.env.example` to `.env`. Fill in `GOOGLE_API_KEY` from [Google AI Studio](https://aistudio.google.com/apikey). `LANGSMITH_API_KEY` is optional and turns on tracing.

Without a Gemini key, the app uses keyword rules. That mode is enough to walk through the flow. It understands common phrases and does not translate a Hindi reply into English.

**4. Open the page**

```text
python -m repair_agent web
```

Go to [http://127.0.0.1:8000](http://127.0.0.1:8000). Pick a customer, start the call, and answer as that customer. **Run all 10 calls** plays a prepared day. Selecting a customer afterwards shows that customer's saved call.

## Commands

| Command | What it does |
|---|---|
| `python -m repair_agent web` | Starts the demo page |
| `python -m repair_agent day` | Runs prepared calls for all 10 visits and prints the schedule |
| `python -m repair_agent list` | Lists the visits |
| `python -m repair_agent call 1` | Lets you answer visit 1 in the terminal |
| `python -m repair_agent cases` | Runs the eight test cases and writes `docs/test-results.md` |
| `python -m repair_agent db` | Prints the schedule query and sample MongoDB documents |
| `python -m repair_agent ask "Is there a warranty?"` | Asks the FAQ directly |
| `python -m repair_agent traces --share` | Records one successful and one failed LangSmith trace |
| `python -m repair_agent reset` | Reloads the mock data |

Add `--offline` to skip Gemini, for example `python -m repair_agent --offline day`.

## Settings

| Variable | Meaning | Default |
|---|---|---|
| `GOOGLE_API_KEY` | Gemini API key. Empty means keyword mode. | empty |
| `GEMINI_MODEL` | Chat model | `gemini-3.5-flash-lite` |
| `GEMINI_EMBEDDING_MODEL` | Embedding model for FAQ search | `gemini-embedding-001` |
| `LANGSMITH_API_KEY` | LangSmith API key. Tracing stays off when this is empty. | empty |
| `LANGSMITH_TRACING` | Turns tracing on | `true` in `.env.example` |
| `LANGSMITH_PROJECT` | LangSmith project name | `shramii-repair-calls` |
| `LANGSMITH_ENDPOINT` | Needed when the LangSmith account is outside the default US region | `https://api.smith.langchain.com` |
| `DATABASE_URL` | Main PostgreSQL database | local Docker on port 5433 |
| `TEST_DATABASE_URL` | Separate database for tests and test cases | local `repair_test` |
| `MONGO_URL` | MongoDB address | local Docker on port 27018 |
| `MAX_MODEL_CALLS` | After this many Gemini calls, the app switches to keyword mode | `0` (no limit) |

## Inspect the data

Locally, open the database shells:

```text
docker compose exec postgres psql -U repair -d repair
docker compose exec mongo mongosh repair
```

Then run `python -m repair_agent day` and use the queries in the [technical notes](TECHNICAL.md#inspect-the-databases).

The hosted demo keeps PostgreSQL and MongoDB inside the same Render container. Those databases listen only inside the container. The schedule on the page is the current PostgreSQL state. You can also read it as JSON at [https://repair-call-agent.onrender.com/api/overview](https://repair-call-agent.onrender.com/api/overview). Hosted data is wiped when the service restarts.

## Tests

```text
python -m pytest -q
```

The 28 tests use keyword mode and the `repair_test` databases, so they leave the demo data alone. Start Docker first.

## Hosted demo

`Dockerfile` builds one container with the app, PostgreSQL, and MongoDB. [`render.yaml`](render.yaml) describes the Render web service. Set `GOOGLE_API_KEY` when you create the service.

The public link is for demonstration:

- The free service sleeps after idle time and takes about a minute to wake up.
- Everyone with the link shares the same schedule.
- After 400 Gemini calls, the app switches to keyword mode. The count resets when the service restarts.

## Project layout

```text
repair_agent/          agents, graph, model calls, databases, demo page
data/                  mock visits, FAQ, labeled extraction examples
db/                    PostgreSQL schema and schedule query
deploy/                container start script
docs/                  test conversations, LangSmith links, demo video, integration design
tests/                 automated tests
TECHNICAL.md           approach, diagrams, and data model
```

## Limits

- The conversation is typed.
- Rescheduling covers tomorrow only. Any technician can take any appliance.
- A waitlisted customer is assigned a freed slot directly.
- A call in progress is kept in memory. Restarting the server drops it.
- The mock day moves forward when the stored date is no longer tomorrow.
