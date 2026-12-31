# InputLayer + ADK: agents that wait for a person

Sometimes an agent needs information that only a person has. That person is not in the
chat, and may take days to answer.

[ADK](https://adk.dev) knows how to pause an agent and resume it later. It does not reach
the person, show the questions, or keep a deadline. InputLayer does: your agent sends the
questions, gets a link, and receives structured answers.

These demos connect the two.

**Start here: [`adk-2.0/expense-report`](adk-2.0/expense-report/README.md).** An agent checks
an expense report, asks the employee about everything that does not match, and writes the
final report with what changed. It uses the newest InputLayer features: answers already
filled in, a reference that finds the paused session, and a claim that lets only one
process resume it.

The other three show each way to pause, with the same small scenario: **registering a
supplier**.

| Demo | ADK | Who decides to ask | How it pauses |
|---|---|---|---|
| [`adk-1.0/long-running-tool`](adk-1.0/README.md) | 1.x | The model | `LongRunningFunctionTool` |
| [`adk-2.0/long-running-tool`](adk-2.0/README.md) | 2.x | The model | `LongRunningFunctionTool` |
| [`adk-2.0/request-input`](adk-2.0/README.md) | 2.x | You, in the workflow | `RequestInput` |

New project? Use ADK 2.x. The README of each version shows, step by step, how its demos
were built.

![The agent sends questions to InputLayer, gets a link and gives it to the person. The process ends. Days later the person answers, and InputLayer returns the answers to the same agent session.](images/interview-cycle.png)

## Let a coding agent run it for you

Clone this repository, open it in [Claude Code](https://code.claude.com) and ask:

> Run the expense report demo

It prepares everything, runs the agent, waits for your answers and opens the final report.
Then it can do the same in your Google Cloud project, and remove it all when you finish. You
only fill in the keys, in a file that it does not read, and answer the interview. It asks
before anything that costs money.

The steps are in a [skill](.claude/skills/run-expense-demo/SKILL.md), in plain text. Other
coding agents find it through [`AGENTS.md`](AGENTS.md).

## Run a demo by hand

The expense report has [its own steps](adk-2.0/expense-report/README.md#run-it). For the
others, you need [uv](https://docs.astral.sh/uv/), the key of an InputLayer agent, and a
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
agent is resumed with `status: expired` and the answers of whoever finished. If you cancel
the interview, the same happens with `status: canceled`. Neither one is an approval.

**Can the same answer resume the agent twice?** No. A session is reserved before it is
resumed, so a repeated webhook does nothing. If the process dies halfway, another one
tries again after 15 minutes: make sure that your own tools can safely run twice.

## License

[Apache 2.0](LICENSE)
