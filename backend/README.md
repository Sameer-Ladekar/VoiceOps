# Store backend

A small practice store: customers, orders, refunds and subscription bills. The AI agent will act for customers through it. No real money moves.

| File | What it does |
|---|---|
| `schema.sql` | The tables and their rules |
| `store.py` | The store's rules, one function for each of the 8 tools |
| `tools.py` | Checks a tool call before it runs. A call with an unknown tool, or an empty or extra detail, is refused |
| `worker.py` | Pays the refunds in the background |
| `agent.py` | Sends the chat to the fine-tuned model, checks its choice and runs the tool |
| `auth.py` | Login: password check, signed tokens, and who is staff |
| `limits.py` | Request limits, counted in Redis |
| `monitor.py` | Records the outcome and time of every chat, and adds them up for the staff |
| `api.py` | The web API: `/login`, `/chat`, `/tools/{name}`, `/staff/cases` and `/staff/stats` |
| `voice.py` | Turns a voice recording into text with Whisper |
| `chat.html` | The chat page: log in, then type or speak to the agent |
| `db.py`, `settings.py` | Database connection and settings |
| `seed.py` | Adds made-up customers and orders |

## What happens to a customer message

1. The chat and the 8 tool descriptions go to the model. It replies with `call`, `ask` or `refuse`.
2. For a `call`, every detail must be something the customer really typed. If the model made one up, the agent asks for it instead.
3. `tools.py` checks the call, and `store.py` applies the store's rules.
4. If the model server is down or slow, the agent tries once more and then says it is not available. Nothing is changed in the store.

## Who can do what

- A customer logs in with a username or email and gets a signed token (JWT) that ends after 12 hours. Passwords are stored only as scrypt hashes.
- Every tool looks for the order under the logged-in customer. Their id comes from the token, never from the model. So even if the model or the customer gives another person's correct details, nothing happens.
- Only staff can see and close cases.

## Limits

- 20 chat messages a minute for one customer, and 5 login tries a minute for one username from one address. After that the answer is `429` and says how long to wait.
- The count is in Redis, so it stays right when several copies of the API run at once.
- If Redis is down, the store keeps working without limits and writes a warning to the log.

## When many customers chat at once

- The model works on 4 chats at a time, and 16 more may wait for up to 10 seconds. Anyone after that gets a quick `503` that says to try again in 10 seconds.
- This line is counted inside one copy of the API, not in Redis.

## Voice

- Press **Speak**, talk, and press **Stop**. `faster-whisper` writes it down on the store's own machine, so the recording is not sent to another company.
- The text goes into the message box, and the customer checks it before sending. One wrong letter in an email would stop a refund, and spelled names and emails are what the voice model gets wrong most.
- When the message was spoken, the browser also reads the answer aloud. Which voice it uses depends on the browser.
- Voice is optional: `uv sync --extra voice`. The first recording downloads the voice model (about 145 MB). To use a copy on your disk, put its folder in `VOICE_MODEL`.

## Monitoring

`GET /staff/stats?hours=24` (staff only) shows the number of chats, the median and p95 times, the tools used and the outcomes:

| Outcome | Meaning |
|---|---|
| `done`, `ask`, `refuse` | The agent did that |
| `failed` | The store's rules said no |
| `made_up_detail` | The model used a detail that the customer never typed, so the call was stopped |
| `unreadable` | The model's reply did not follow the format |
| `busy`, `model_down`, `error` | The customer got no answer |

The log never holds what the customer wrote.

## Why an order can't be refunded twice

1. `FOR UPDATE` locks the order, so a second request waits for the first one.
2. The second request then finds the existing refund and returns it.
3. `UNIQUE (order_id)` in the database blocks a second refund even if the Python code has a bug.

One test sends 20 return requests at the same moment and checks that there is exactly one refund. Without the lock, that test fails.

## Paying refunds in the background

1. `start_return` saves the refund and a job in one transaction, and the customer gets an answer right away.
2. A separate program, the worker, takes the job and pays the refund. The status goes from `requested` to `paid`. The payment is only pretend.
3. If the payment fails, it waits 10, 20, 40 and then 80 seconds between tries. After 5 failed tries, the staff get a case.

Several workers can run at once: `FOR UPDATE SKIP LOCKED` gives each one a different job. If a worker crashes, its job becomes free again.

The jobs are in Postgres and not in Redis, because then a refund and its job are saved together or not at all.

## Run it

Copy `.env.example` to `.env` and fill in two Postgres databases, a Redis address and a secret for the login tokens. Then:

```
uv sync
uv run python -m voiceops.seed
uv run uvicorn voiceops.api:app --reload
```

To pay the refunds, run the worker in a second terminal. Stop it with Ctrl+C when you are done, because it keeps a free cloud database awake:

```
uv run python -m voiceops.worker
```

The chat also needs a model server on port 8080, such as llama.cpp with the small model from `notebooks/05_make_small.ipynb`:

```
llama-server -m voiceops-q4.gguf -c 4096 -np 1 --port 8080
```

Open http://localhost:8000 and log in with `asha01` (or `asha@example.com`) and `practice-store`. `staff1` has the same password. All endpoints are listed at http://localhost:8000/docs.

The made-up data can be reset with `uv run python -m voiceops.seed --reset`. Run the tests with `uv run pytest`.
