# Expense report (ADK 2.x)

An agent checks an expense report against the receipts and the policy of the company.
What it cannot solve alone it asks the employee, in **one** [InputLayer](https://input-layer.com)
interview. Days later it resumes, checks the answers and writes the final report.

> [!IMPORTANT]
> This demo needs `client_reference`, `initial_value` and `claim_interview_request`, which
> are not in the production API of InputLayer yet.

The [sample report](app/data/report.json) has six expenses and three problems:

| Expense | Problem | What the employee gets |
|---|---|---|
| Taxi | The receipt is of another ride | A file upload |
| Hotel | $480.00 reported, $408.00 in the receipt | The amount, already filled in, to correct |
| Dinner | No guests nor business reason | The description, already filled in, to complete |

Each expense is a named block of the interview, with its receipt next to the question.

## Run it

You need [uv](https://docs.astral.sh/uv/), a key of an
[InputLayer](https://input-layer.com) agent and a
[Gemini](https://aistudio.google.com/apikey) key.

```bash
cp .env.example .env   # fill in the two keys
```

```bash
uv run python -m app.main start
```

The agent reads the receipts, prints the link of the interview and **the process ends**.
Open the link and answer as the employee. For the taxi, send
[this receipt](../../samples/expense-report/to-send/taxi-march-10.png).

```bash
uv run python -m app.main watch
```

It resumes the agent and prints the address of the report: what changed appears before (in
red) and after, with both images.

### Try to break it

- **Answer nonsense** in the dinner. The agent asks once more, only about the dinner.
- **Run `watch` in two terminals**, then answer. Only one of them resumes the agent.

## How it works

1. `request_interview` is a `LongRunningFunctionTool`. It creates the interview and returns
   `pending`, and the agent stops. The session stays in the database.
2. The interview carries a `client_reference` with the session and the paused call. No
   table of your own has to link interviews to sessions.
3. `resume` calls `claim_interview_request`. InputLayer gives the answers, the
   `client_reference` and a `claim_code` to one process only.
4. The answers go back to the agent as the result of the paused call.
5. `finish_interview_request` closes the work. If the run fails,
   `release_interview_request` lets it be tried again at once. If the process dies, the
   claim ends by itself in 15 minutes.

| File | What it has |
|---|---|
| [`app/agent.py`](app/agent.py) | The agent and its instruction |
| [`app/tools.py`](app/tools.py) | Reading receipts, asking the employee, finishing the report |
| [`app/run.py`](app/run.py) | Start, claim and resume |
| [`app/rules.py`](app/rules.py) | What the model cannot decide alone |
| [`app/receipts.py`](app/receipts.py) | From an image to a few fields |
| [`app/inputlayer.py`](app/inputlayer.py) | The calls to InputLayer |
| [`app/html_report.py`](app/html_report.py) | The final report |

Three choices worth copying:

- **The model judges texts, and code guards money.** The model decides whether a
  description is good enough. `rules.py` compares amounts and dates again and applies the
  limits, so no convincing answer can release a payment.
- **Images stay out of the session.** A separate call reads each receipt, and the
  conversation gets only the seller, the date and the total.
- **Files are downloaded when the agent resumes.** Their links expire within an hour.

If the action after the interview must never repeat, such as a payment, also use the id of
the interview as its idempotency key: a process can die between paying and finishing.

## Tests

They use a scripted model and a simulated InputLayer, so they need no key.

```bash
uv run pytest
```
