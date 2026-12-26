# Store backend

A small practice store: customers, orders, refunds and subscription bills. The AI agent will act for customers through it. No real money moves.

| File | What it does |
|---|---|
| `schema.sql` | The tables and their rules |
| `store.py` | The store's rules, one function for each of the 8 tools |
| `tools.py` | Checks a tool call before it runs. A call with an unknown tool, or an empty or extra detail, is refused |
| `agent.py` | Sends the chat to the fine-tuned model, checks its choice and runs the tool |
| `auth.py` | Login: password check, signed tokens, and who is staff |
| `limits.py` | Request limits, counted in Redis |
| `api.py` | The web API: `/login`, `/chat`, `/tools/{name}` and `/staff/cases` |
| `db.py`, `settings.py` | Database connection and settings |
| `seed.py` | Adds made-up customers and orders |

## What happens to a customer message

1. The chat and the 8 tool descriptions go to the model. It replies with `call`, `ask` or `refuse`.
2. For a `call`, every detail must be something the customer really typed. If the model made one up, the agent asks for it instead.
3. `tools.py` checks the call, and `store.py` applies the store's rules.
4. If the model server is down or slow, the agent tries once more and then says it is not available. Nothing is changed in the store.

## Who can do what

- A customer logs in and gets a signed token (JWT) that ends after 12 hours. Passwords are stored only as scrypt hashes.
- Every tool looks for the order under the logged-in customer. Their id comes from the token, never from the model. So even if the model or the customer gives another person's correct details, nothing happens.
- Only staff can see and close cases.

## Limits

- 20 chat messages a minute for one customer, and 5 login tries a minute for one username from one address. After that the answer is `429` and says how long to wait.
- The count is in Redis, so it stays right when several copies of the API run at once.
- If Redis is down, the store keeps working without limits and writes a warning to the log.

## Why an order can't be refunded twice

1. `FOR UPDATE` locks the order, so a second request waits for the first one.
2. The second request then finds the existing refund and returns it.
3. `UNIQUE (order_id)` in the database blocks a second refund even if the Python code has a bug.

One test sends 20 return requests at the same moment and checks that there is exactly one refund. Without the lock, that test fails.

## Run it

Copy `.env.example` to `.env` and fill in two Postgres databases, a Redis address and a secret for the login tokens. Then:

```
uv sync
uv run python -m voiceops.seed
uv run uvicorn voiceops.api:app --reload
```

Open http://localhost:8000/docs. Use `POST /login` with `asha01` and `practice-store`, then paste the token under **Authorize**. `staff1` has the same password.

The made-up data can be reset with `uv run python -m voiceops.seed --reset`. Run the tests with `uv run pytest`.
