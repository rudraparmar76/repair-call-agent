# Integration design

**Idea:** the agent system runs as a separate service next to the booking platform. The platform stays the owner of bookings. The agent service only reads bookings and asks the platform's API to change them.

```mermaid
flowchart LR
    S["Daily scheduler"] --> Q["Call queue"]
    B["Booking platform"] -->|"GET tomorrow's bookings"| S
    B -->|"webhook: booking.cancelled"| Q
    Q --> A["Agent service"]
    A <-->|"call + webhooks"| T["Telephony: Twilio/Exotel"]
    T <--> C((Customer))
    A <--> L["Speech + LLM"]
    A -->|"PATCH booking, reserve slot"| B
    A --> P[(PostgreSQL)]
    A --> M[(MongoDB)]
    A -->|"create ticket"| H["Support desk"]
```

## APIs

| Direction | Endpoint | Purpose |
|---|---|---|
| Agent → platform | `GET /bookings?date=tomorrow` | List visits to confirm |
| Agent → platform | `GET /slots?date=tomorrow` | See free technician slots |
| Agent → platform | `POST /bookings/{id}/confirm` | Mark a visit confirmed and attach details |
| Agent → platform | `POST /bookings/{id}/reschedule` | Move a visit; the platform locks the slot |
| Agent → platform | `POST /bookings/{id}/cancel` | Cancel and release the slot |
| Agent → platform | `POST /waitlist/{id}/assign` | Offer a freed slot to a waiting customer |
| Platform → agent | `POST /campaigns` | Start calls for a given day |
| Agent → support | `POST /tickets` | Hand a case to a person |

Calls use OAuth service credentials, and every write carries an `Idempotency-Key`.

## Webhooks

- **Telephony → agent:** `call.answered`, `call.keypress`, `call.no_answer`, `call.ended`. Signatures are verified.
- **Platform → agent:** `booking.cancelled` and `booking.updated` stop or refresh a queued call.
- **Agent → platform:** `campaign.completed` says the day's calls are done.

## Database tables

- **PostgreSQL:** `customers` (with `do_not_call`), `technicians`, `visits`, `waitlist`, `call_responses`, `final_schedule`. Production adds `campaigns`, `call_jobs` (unique on `visit_id + date`), `processed_webhooks` (unique event id) and `outbox`.
- **MongoDB:** `call_transcripts`, `extracted_details`, `decision_logs`. Old transcripts expire automatically after a set retention period.
- Rows link to the platform through an `external_booking_id`.

## Failure handling

| Failure | What happens |
|---|---|
| Webhook delivered twice | Event id is checked, so it is applied once |
| Customer does not answer | Retry once after a gap, then keep the visit unconfirmed and send an SMS |
| LLM or speech service down | Retry with backoff, then create a human ticket |
| Platform API down | Save the change in `outbox` in the same transaction and retry; park repeated failures for review |
| Two people want one slot | Unique constraint on technician + date + slot; the loser is offered another slot |
| Worker crashes mid-call | Graph state is stored in a durable checkpoint and the job resumes |
| Consent withdrawn | `do_not_call` is checked just before every dial |
| Stuck campaign | Alerts on error rate and on growing handoff queue, traced in LangSmith |
