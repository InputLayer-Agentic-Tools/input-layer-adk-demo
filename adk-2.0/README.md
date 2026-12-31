# ADK 2.x: two ways to wait for a person

ADK 2.x has two ways to pause for a person, and InputLayer works with both. The question
that separates them is: **who decides that the interview happens?**

| | [`request-input`](request-input) | [`long-running-tool`](long-running-tool) |
|---|---|---|
| Who decides | You. It is a step of the workflow | The model, when something is missing |
| Does it always ask? | Yes | Only if needed |
| Questions | The same for everybody, in the code | Written by the model |
| ADK feature | `Workflow` with `RequestInput` | `LongRunningFunctionTool` |
| Main risk | Asking what you already know | Asking too much, or forgetting to |
| Good for | Onboarding, triage, inspections | Assistants and open-ended tasks |

Choose `RequestInput` if you can draw the process on paper. Choose
`LongRunningFunctionTool` if you cannot. They also combine: a fixed interview first, then
an agent that asks again if an answer is unclear.

To run the demos, see the [main README](../README.md).

![With RequestInput, you decide: create interview, wait for person, review, approve or reject. With LongRunningFunctionTool, the model decides: it calls request_interview and register_supplier if needed.](../images/two-ways.png)

## How they were built

### 1. Generate the projects

Both come from the Agents CLI, ready for Cloud Run and with the sessions in Cloud SQL:

```bash
uvx google-agents-cli setup
agents-cli scaffold create request-input \
  --agent adk_python --prototype \
  --deployment-target cloud_run --session-type cloud_sql
```

We then changed four things in the generated code:

- **Local sessions.** The scaffold keeps them in memory when there is no Cloud SQL. A
  paused agent would be lost, so `app/app_utils/services.py` uses a SQLite file.
- **The server.** `app/fast_api_app.py` creates the bridge and has the commented webhook
  line. Telemetry goes to Google Cloud only when running there.
- **The key.** `.env` uses an AI Studio key instead of a Google Cloud project.
- **Sample tests.** We removed the evals and the server test: they talk about the weather,
  and here each run could create a real interview.

### 2A. `RequestInput`: the interview is a step

[`request-input/app/agent.py`](request-input/app/agent.py) draws the process:

```python
edges=[
    ("START", create_interview, wait_for_person, check_deadline),
    (
        check_deadline,
        {
            "expired": handle_expired,
            "canceled": handle_canceled,
            "answered": reviewer,
        },
    ),
    (reviewer, route_decision),
    (route_decision, {"approved": approve, "rejected": reject}),
]
```

The pause is one node, in [`request-input/app/nodes.py`](request-input/app/nodes.py):

```python
yield RequestInput(
    interrupt_id=f"interview-{node_input['interview_request_id']}",
    message=f"Waiting for the answers at {url}",
    payload=node_input,
)
```

The answers become the output of this node, and the next one receives them. Creating the
interview and waiting are separate nodes, so that resuming never creates a second one.

Only `reviewer` uses a model. The rest is plain Python, and always runs the same way.

![create_interview, wait_for_person, check_deadline. If expired, handle_expired. If answered, reviewer, the only step that uses a model, then route_decision, which leads to approve or reject.](../images/workflow.png)

The image leaves out one route: a canceled interview goes to `handle_canceled`, and ends
there without registering anything.

### 2B. `LongRunningFunctionTool`: the model asks

[`long-running-tool/app/agent.py`](long-running-tool/app/agent.py) has no process, only an
instruction ("never guess, ask the supplier for what is missing") and two tools:

```python
tools=[LongRunningFunctionTool(request_interview), register_supplier]
```

`request_interview` creates the interview and returns `pending` and the link. The model
tells the user, and the run ends. The [ADK 1.x README](../adk-1.0/README.md) goes through
this tool in detail: the code is the same.

**Why not the `request_input` tool of ADK 2.x?** It also lets the model ask, but the
question goes to whoever is in the chat. It does not reach somebody else.

### 3. Save the pause and resume

This part is the same for both. ADK marks both pauses as a function call that waits for an
answer:

| | Name of the call | Id of the call |
|---|---|---|
| `RequestInput` | `adk_request_input` | The `interrupt_id` you chose |
| `LongRunningFunctionTool` | The name of your function | Created by ADK |

The plugin saves that name and id with the interview. The bridge later sends a
`FunctionResponse` with them, in the same session, and ADK continues from there:

```python
app = App(
    root_agent=root_agent,
    name="app",
    plugins=[InterviewPlugin(PendingStore(database_url()))],
    resumability_config=ResumabilityConfig(is_resumable=True),
)
```

## On Cloud Run: who wakes up a sleeping agent?

The agent does not sleep inside a process. The run ends, the session stays saved, and
Cloud Run can go down to zero instances. **An HTTP request wakes it up**, and the
InputLayer webhook is where that request begins.

![Pause: your app starts the agent, a private Cloud Run service. It creates the interview in InputLayer, saves the session in Agent Platform and the files in Cloud Storage, and goes down to 0 instances. Resume: the person answers, and InputLayer sends a signed webhook to a public Cloud Run service, which puts the resume in Cloud Tasks. The queue calls the agent, which gets the answers from InputLayer, loads the session and saves the report.](../images/cloud-run.png)

This is the design we recommend for production, and [`expense-report`](expense-report/README.md#run-it-in-google-cloud)
has it ready: `./deploy.sh` creates everything in your project. Three choices matter:

- **Two services.** Only the webhook is public. It checks the signature and cannot read
  any key, session or file. The agent is private.
- **A queue in between.** The webhook answers at once, and Cloud Tasks waits up to 15
  minutes for the agent and tries again if it fails.
- **No database to manage.** Agent Platform keeps the paused sessions.

Without a webhook, **Cloud Scheduler** can run `python -m app.main watch --once` from time
to time, as a Cloud Run job.

**The Pub/Sub trigger of ADK does not resume an agent.** It can start one, but it creates a
new session for every message. Resuming needs the old session.

### The two demos of this page

We ran `request-input` and `long-running-tool` locally, not on Cloud Run. The scaffold
prepared them for a single service with Cloud SQL. To deploy one, copy the design above,
because that single server also has the ADK web UI and API, which must not be public, and
`agents-cli deploy` sends the values of `.env` as plain variables instead of secrets.
