# ADK 1.x: the agent decides when to ask

A purchasing agent registers suppliers. If the user gave everything, it registers at once.
If something is missing, it writes the questions and interviews the supplier.

ADK 1.x has one good way to do this: `LongRunningFunctionTool`. (`RequestInput` arrived in
[ADK 2.0](../adk-2.0/README.md).) To run the demo, see the [main README](../README.md).

![The model checks if anything is missing. If not, it calls register_supplier. If so, it calls request_interview, waits for the person, and then calls register_supplier.](../images/agent-decides.png)

## How it was built

### 1. Create the project

The Agents CLI only generates ADK 2.x projects, so this one was written by hand with the
same layout. The version is pinned, or `pip` would install ADK 2:

```toml
dependencies = ["google-adk>=1.40,<2", ...]
```

A manifest lets the Agents CLI recognize it:

```bash
agents-cli scaffold enhance --from-adk-project
```

### 2. Write the tool that asks

`request_interview`, in [`app/tools.py`](long-running-tool/app/tools.py), creates the
interview and returns at once:

```python
return {
    "status": "pending",
    "interview_request_id": created["id"],
    "interview_url": interview_url(created),
}
```

If InputLayer refuses a question, the tool returns the list of problems instead, and the
model fixes them by itself.

> ADK 1.x cannot describe a parameter of type `list[Question]`, nor an optional list. That
> is why the tool takes a single Pydantic model, `interview: Interview`.

### 3. Tell ADK that it is a long-running tool

In [`app/agent.py`](long-running-tool/app/agent.py):

```python
tools=[LongRunningFunctionTool(request_interview), register_supplier]
```

The model sees the pending result, tells the user that it asked, and the run ends.

### 4. Remember who is waiting

The answer may come days later, in another process. Two things have to be in a database:

- **the session**, with `DatabaseSessionService` instead of the in-memory one;
- **the link between the interview and the paused call**, which the plugin saves:

```python
app = App(..., plugins=[InterviewPlugin(PendingStore(database_url()))])
```

It is a plugin so that it works however the agent was started: terminal, web UI or API.

![The database keeps two tables, sessions and pending_interviews. Both hold the same call id. No process is running.](../images/saved-during-the-wait.png)

### 5. Wake the agent up

[`app/inputlayer/bridge.py`](long-running-tool/app/inputlayer/bridge.py) sends the answers
as the final result of the paused call, in the same session:

```python
types.FunctionResponse(id=call_id, name="request_interview", response=interview)
```

The id is what matters: it tells ADK which call this answers.

![The agent creates the interview, saves the session and the call id, and sends the link. The process ends. After the person answers, the InputLayer webhook wakes the agent up, or the agent finds out by polling. A new process reads the answers, loads the session and resumes it with a FunctionResponse.](../images/pause-and-resume.png)

## Moving to ADK 2.x

The tool, the plugin and the bridge do not change. The
[2.x version](../adk-2.0/long-running-tool) differs only in the scaffold and in one
setting, `ResumabilityConfig`.
