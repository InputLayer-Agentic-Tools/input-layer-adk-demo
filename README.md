# InputLayer + ADK: agents that wait for a person

Sometimes an agent needs information that only a person has. That person is not in the
chat, and may take days to answer.

[ADK](https://adk.dev) knows how to pause an agent and resume it later. It does not reach
the person, show the questions, or keep a deadline. InputLayer does: your agent sends the
questions, gets a link, and receives structured answers.

These demos connect the two. The scenario is always the same: **registering a supplier**.

| Demo | ADK | Who decides to ask | How it pauses |
|---|---|---|---|
| [`adk-1.0/long-running-tool`](adk-1.0/README.md) | 1.x | The model | `LongRunningFunctionTool` |
| [`adk-2.0/long-running-tool`](adk-2.0/README.md) | 2.x | The model | `LongRunningFunctionTool` |
| [`adk-2.0/request-input`](adk-2.0/README.md) | 2.x | You, in the workflow | `RequestInput` |

New project? Use ADK 2.x. The README of each version shows, step by step, how its demos
were built.

> **[Diagram 1: the whole cycle]**
> Five boxes from left to right: "Your agent", "InputLayer", "Person", "InputLayer",
> "Your agent". Arrows: (1) agent to InputLayer, "questions"; (2) InputLayer to agent,
> dashed, "link"; (3) agent to person, "link, through your own channel"; (4) person to
> InputLayer, "answers, days later"; (5) InputLayer to agent, "answers". Under the first
> agent box, a moon and "process ends, session saved". Under the last one, a sun and
> "same session continues".

## Run a demo

You need [uv](https://docs.astral.sh/uv/), the key of an InputLayer agent, and a
[Google AI Studio key](https://aistudio.google.com/apikey).

```bash
cd adk-2.0/long-running-tool
cp .env.example .env   # then fill in the two keys
uv sync
uv run python -m app.main start "Register Acme as a supplier"
```

The agent prints a link and **the process ends**. Open the link and answer. Then:

```bash
uv run python -m app.main watch
```

A new process finds the answers, wakes the agent up and prints how it went. For
`request-input`, the text of `start` is just the name of the supplier: `start "Acme"`.

> There is no sandbox. Each run creates a real interview, which counts in the monthly
> limit of your plan. The tests use fakes and cost nothing: `uv run pytest`.

## How the agent wakes up

| | Polling (default) | Webhook |
|---|---|---|
| How | `watch` asks InputLayer every 15 seconds | InputLayer calls your server |
| Public https address | Not needed | Needed |
| Good for | Your machine, a scheduled job | A deployed agent |

To use the webhook, remove the `#` from this line of `app/fast_api_app.py`:

```python
# app.include_router(webhook.router)
```

Then register `https://<your address>/inputlayer-webhook` in your agent and put the
secret you get in `INPUTLAYER_WEBHOOK_SECRET`. The secret is shown only once.

Both ways end in the same function, `resume_if_answered`, so you can keep polling now and
then as a safety net. InputLayer tries a webhook 8 times, over a little more than an hour.

## What is in `app/inputlayer`

Copy this folder into your project. It is the same in every demo (`./check_copies.sh`).

| File | What it does |
|---|---|
| `client.py` | Creates and reads interviews |
| `plugin.py` | ADK plugin that notices the pause and saves it |
| `store.py` | Table that links each interview to its paused session |
| `bridge.py` | Reads the answers and resumes the session |
| `webhook.py` | Checks the signature and calls the bridge |

## Common questions

**Can I just connect the InputLayer MCP server to ADK?** The agent would create the
interview, but nothing would wake it up. An MCP tool returns at once, like any other tool.

**What if the person never answers?** The interview expires (7 days by default) and the
agent is resumed with `status: expired` and the answers of whoever finished.

**Can the same answer resume the agent twice?** No. A session is reserved before it is
resumed, so a repeated webhook does nothing. If the process dies halfway, another one
tries again after 15 minutes: make sure that your own tools can safely run twice.
