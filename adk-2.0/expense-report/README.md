# Expense report (ADK 2.x)

An agent checks an expense report against the receipts and the policy of the company.
What it cannot solve alone it asks the employee, in **one** [InputLayer](https://input-layer.com)
interview. Days later it resumes, checks the answers and writes the final report.

The [sample report](app/data/report.json) has six expenses and three problems:

| Expense | Problem | What the employee gets |
|---|---|---|
| Taxi | The receipt is of another ride | A file upload |
| Hotel | $480.00 reported, $408.00 in the receipt | The amount, already filled in, to correct |
| Dinner | No guests nor business reason | The description, already filled in, to complete |

Each expense is a named block of the interview, with its receipt next to the question.

This is the report of a real run. Dana corrected the hotel, but explained the difference with
"I tried to make so extra money", and the agent refused the expense. Click to see all of it:

<a href="../../images/expense-report.png"><img src="../../images/expense-report-preview.png" width="420" alt="Top of the final report: the total went from $1,011.65 to $531.65. Four expenses are approved, a manager decides one, and the hotel is not paid."></a>

## Run it

**The easy way:** open this repository in Claude Code and ask "Run the expense report demo".
It [does the steps below](../../.claude/skills/run-expense-demo/SKILL.md) and calls you when
it needs you.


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
[this receipt](../../samples/expense-report/to-send/taxi-march-10.png). Each interview counts
in the monthly limit of your InputLayer plan.

```bash
uv run python -m app.main watch
```

It resumes the agent and prints the address of the report: what changed appears before (in
red) and after, with both images.

### Try to break it

- **Answer nonsense** in the dinner. The agent asks once more, only about the dinner.
- **Run `watch` in two terminals**, then answer. Only one of them resumes the agent.

## Run it in Google Cloud

In your machine, `watch` asks InputLayer for news. In the cloud nothing has to run during
the wait: InputLayer calls you when the interview is over.

![Pause: your app starts the agent, a private Cloud Run service. It creates the interview in InputLayer, saves the session in Agent Platform and the files in Cloud Storage, and goes down to 0 instances. Resume: the person answers, and InputLayer sends a signed webhook to a public Cloud Run service, which puts the resume in Cloud Tasks. The queue calls the agent, which gets the answers from InputLayer, loads the session and saves the report.](../../images/cloud-run.png)

| Part | Why |
|---|---|
| **`expense-webhook`**, public Cloud Run service | Checks the signature and queues the resume. It answers at once and cannot read any key, session or file |
| **Cloud Tasks** | Calls the agent, for up to 15 minutes, and tries again if it fails |
| **`expense-agent`**, private Cloud Run service | Runs the agent. Only the queue and you can call it |
| **Agent Platform Sessions** | Keeps the paused session, with no database to manage |
| **Cloud Storage** | Keeps the receipts and the reports |
| **Secret Manager** | Keeps the keys |

Both services go down to zero instances while the employee thinks. The agent code is the
same: [`app/services.py`](app/services.py) only changes where sessions and files live.

### Deploy

You need the [gcloud CLI](https://cloud.google.com/sdk/docs/install), signed in, and a
project with billing. Create one just for the demo, so that removing it is one command.
**These resources are paid**, although a few runs cost very little.

```bash
./deploy.sh YOUR_PROJECT_ID
```

The first run creates nothing: it prints the address of your webhook. Set it in your
InputLayer agent, put the secret you get in `.env`, as `INPUTLAYER_WEBHOOK_SECRET`, and
run the script again. It takes a few minutes, and you can repeat it to update the code.

Use one InputLayer agent for the cloud and another for your machine. The webhook of an
agent receives all its interviews, and the cloud does not have your local sessions.

### Try it

Open the private service in your machine, with your Google account:

```bash
gcloud run services proxy expense-agent --project=YOUR_PROJECT_ID --region=us-central1
```

In another terminal, send the report:

```bash
curl -X POST localhost:8080/reports -H "Content-Type: application/json" -d @app/data/report.json
```

After about a minute you get the `session_id` and the `interview_url`. Answer the
interview, wait a little and open `http://localhost:8080/reports/SESSION_ID`.
While there is no report, that address shows the link that waits for an answer.

If nothing happens, read what the agent said:

```bash
gcloud run services logs read expense-agent --project=YOUR_PROJECT_ID --region=us-central1
```

### Remove everything

If the project was only for the demo, this deletes it with all its resources:

```bash
gcloud projects delete YOUR_PROJECT_ID
```

Remove the webhook from your InputLayer agent too.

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
| [`app/services.py`](app/services.py) | Where sessions and files live, in your machine and in the cloud |
| [`app/webhook.py`](app/webhook.py), [`app/server.py`](app/server.py) | The public and the private service |

Three choices worth copying:

- **The model judges texts, and code guards money.** The model decides whether a
  description is good enough. `rules.py` compares amounts and dates again and applies the
  limits, so no convincing answer can release a payment.
- **Images stay out of the session.** A separate call reads each receipt, and the
  conversation gets only the seller, the date and the total.
- **Files are downloaded when the agent resumes.** Their links expire within an hour.

The queue does not replace the claim. InputLayer can send a webhook twice, and Cloud Tasks
can deliver a task twice: only the claim makes sure that the agent resumes once.

If the action after the interview must never repeat, such as a payment, also use the id of
the interview as its idempotency key: a process can die between paying and finishing.

## Tests

They use a scripted model and a simulated InputLayer, so they need no key.

```bash
uv run --extra cloud pytest
```
