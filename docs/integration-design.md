# Integration design

This page describes how the confirmation agent would plug into an existing booking platform. The current repository is a text simulation. The APIs and webhooks below are the design for that connection. They are not implemented in this demo.

The booking platform stays the owner of customers, visits, and technician slots. The agent reads tomorrow's bookings, runs the call, and asks the platform to confirm, cancel, reschedule, or hold a visit. The platform applies the change and keeps the unique slot rule.

```mermaid
flowchart LR
    Platform["Booking platform"] -->|"tomorrow's visits and free slots"| Agent["Confirmation agent"]
    Agent -->|"confirm, cancel, reschedule, hold"| Platform
    Agent <-->|"place call and receive replies"| Phone["Telephony provider"]
    Phone <--> Customer((Customer))
    Agent --> Model["Speech and language model"]
    Agent --> PG[(PostgreSQL)]
    Agent --> Mongo[(MongoDB)]
    Agent -->|"unclear or urgent case"| Desk["Human team"]
```

## APIs

| Direction | Call | Purpose |
|---|---|---|
| Agent to platform | `GET /visits?date=tomorrow` | List visits to confirm |
| Agent to platform | `GET /slots?date=tomorrow` | See which technician slots are free |
| Agent to platform | `POST /visits/{id}/confirm` | Mark the visit confirmed and save the problem and landmark |
| Agent to platform | `POST /visits/{id}/reschedule` | Move the visit. The platform locks the new slot |
| Agent to platform | `POST /visits/{id}/cancel` | Cancel the visit and free the slot |
| Agent to platform | `POST /visits/{id}/hold` | Keep the slot while a person handles the case |
| Agent to platform | `POST /waitlist/{id}/assign` | Give a freed slot to a waiting customer |
| Platform to agent | `POST /campaigns` | Start confirmation calls for one day |
| Agent to human team | `POST /handoffs` | Open a case with the reason, transcript, and held slot |

Each write carries the visit id and an idempotency key, so a retry does not apply the same change twice. The platform rejects a second booking for the same technician, date, and slot.

## Webhooks

| From | Event | What happens |
|---|---|---|
| Telephony provider | `call.answered`, `call.keypress`, `call.speech`, `call.no_answer`, `call.ended` | The agent continues or ends that call |
| Booking platform | `visit.cancelled`, `visit.updated` | The agent stops or refreshes a call that has not finished |
| Confirmation agent | `campaign.completed` | The platform learns that the day's calls are done |

Webhook signatures are checked. Each event id is stored, so a repeated delivery is ignored.

## Database tables

The demo tables stay. Production adds a platform id on each booking and a few tables for the call campaign.

**PostgreSQL, already in the demo**

- `customers`, including `do_not_call`
- `technicians`
- `time_slots`
- `visits`
- `waitlist`
- `call_responses`
- `final_schedule`, with `UNIQUE (technician_id, visit_date, slot)`

**PostgreSQL, added for the platform connection**

- `external_booking_id` on `visits` and `waitlist`, linking each row to the platform
- `campaigns`: one row per calling day
- `call_jobs`: one row per visit and date, so the same visit is not queued twice
- `processed_webhooks`: event id of every webhook already applied
- `outbox`: platform writes saved in the same transaction as the local decision, then retried

**MongoDB**

- `call_transcripts`
- `extracted_details`
- `decision_logs`

Transcripts are kept only for the retention period the company sets.

## Failure handling

| Failure | What happens |
|---|---|
| Customer does not answer | Call once more, then keep the visit unconfirmed. Silence does not cancel the visit. |
| Webhook arrives twice | The stored event id causes the second delivery to be ignored. |
| Language model or speech service fails | Retry, then open a human handoff. Safety and opt-out phrases are still checked on the raw reply. |
| Booking platform is down | Save the write in `outbox` and retry. Repeated failures stay in the outbox for review. |
| Two customers want one slot | The platform's unique slot rule accepts one booking. The other customer is offered another free slot, or a person takes over. |
| A call stops halfway | The call job and graph state are stored, so the call can resume after a restart. |
| Customer asks not to be called | `do_not_call` is checked again just before the next dial. |
| Unclear time, unknown question, or safety risk | The original slot stays on hold and a person receives the case. |

The decision rules stay the same as in the demo: the model reads the reply, and the platform plus the fixed rules decide the booking.
