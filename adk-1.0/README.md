# ADK 1.x: the agent decides when to ask

A purchasing agent registers suppliers. If the user gave everything, it registers at once.
If something is missing, it writes the questions and interviews the supplier.

ADK 1.x has one good way to do this: `LongRunningFunctionTool`. (`RequestInput` arrived in
[ADK 2.0](../adk-2.0/README.md).) To run the demo, see the [main README](../README.md).

> **[Diagram 2: the agent decides]**
> A flowchart. Start: "Register Acme". Diamond: "Is anything missing?" (label it "the
> model decides"). "No" goes to "register_supplier", then "Done". "Yes" goes to
> "request_interview", then a pause symbol "waits for the person", then
> "register_supplier", then "Done".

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

> **[Diagram 3: what is saved during the wait]**
> A database cylinder with two tables. "sessions": session s_abc, with the events
> "Register Acme" and "request_interview, call id adk-13b8". "pending_interviews": one row,
> "interview 123, session s_abc, call adk-13b8, waiting". An arrow joins the two call ids.
> Next to it, a greyed-out process: "nothing is running".

### 5. Wake the agent up

[`app/inputlayer/bridge.py`](long-running-tool/app/inputlayer/bridge.py) sends the answers
as the final result of the paused call, in the same session:

```python
types.FunctionResponse(id=call_id, name="request_interview", response=interview)
```

The id is what matters: it tells ADK which call this answers.

> **[Diagram 4: sequence of the pause and the resume]**
> A sequence diagram with the lanes Agent, Database, InputLayer, Person. Agent to
> InputLayer: "create_interview_request". InputLayer to Agent: "id and link". Agent to
> Database: "save session and call id". A thick line across all lanes: "process ends, days
> pass". Person to InputLayer: "answers". A new Agent process to InputLayer:
> "get_interview_request". Database to Agent: "session and call id". Agent to itself: "run
> with the FunctionResponse, register_supplier".

## Moving to ADK 2.x

The tool, the plugin and the bridge do not change. The
[2.x version](../adk-2.0/long-running-tool) differs only in the scaffold and in one
setting, `ResumabilityConfig`.
