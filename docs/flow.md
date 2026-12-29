# Call flow

One run of this graph handles one customer's call. Each box is a node in [`repair_agent/graph.py`](../repair_agent/graph.py).

```mermaid
flowchart TD
    A["start_call"] -->|"on do-not-call list"| Z([End])
    A -->|"greet and read the menu"| W{{wait_for_customer}}

    W -->|"at the menu"| C["Calling agent"]
    W -->|"after choosing"| D["Detail agent"]

    C -->|"no answer once, wrong key, or pressed 1 or 3"| W
    C -->|"question"| F["FAQ lookup"]
    C -->|"cancel, opt-out, no answer twice, too many tries"| X["Decision agent"]

    D -->|"needs more info, clarification or another slot"| W
    D -->|"question"| F
    D -->|"details complete, cancel, vague, urgent"| X

    F -->|"answered"| W
    F -->|"answer unknown"| X

    X -->|"confirmed, moved, cancelled, unconfirmed"| Z
    X -->|"unclear or urgent"| H["Human handoff"]
    H --> Z
```

If the AI model fails in the calling agent, detail agent or FAQ lookup, the graph also goes to the decision agent and then to a human.

## How data moves

```mermaid
flowchart LR
    U["Web page or terminal"] --> G["LangGraph flow"]
    G --> L["LangChain + Gemini"]
    G --> K["FAQ and price list"]
    G --> P[(PostgreSQL)]
    G --> M[(MongoDB)]
    G -.-> T["LangSmith traces"]
```

## What the shared state holds

`CallState` in [`repair_agent/state.py`](../repair_agent/state.py) carries the booking, the current stage of the conversation, the number of attempts, the transcript, the details collected so far, and the final decision.
