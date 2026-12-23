---
name: run-expense-demo
description: Runs the expense report demo of this repository for the user, from the first setup to the final report, in their machine and then in their Google Cloud project, including removing it afterwards. The user only fills in the keys and answers the interview. Use it whenever someone wants to run, try, test, see, set up or deploy this demo or "the InputLayer demo", asks how to start with this repository, wants it on Google Cloud or Cloud Run, or is stuck in any step of it, even if they do not name the expense report.
---

# Run the expense report demo

You run the commands and the person watches the agent pause and come back. They do only what
you cannot do for them: create the keys, answer the interview, and say yes to what costs
money. Talk in their language, in short messages, and say what each step shows about
InputLayer and ADK. Do not ask them to type a command that you can run.

The demo is in `adk-2.0/expense-report`, and its `README.md` explains the design: read it when
they ask how something works. The commands below start at the root of the repository.

## What needs care

- **Keys stay with the person.** They write them in `.env`, in their editor. Do not read or
  print the content of that file, and do not ask for a key in the chat, because the
  conversation keeps it. `scripts/keys.sh` says which ones are filled without showing them.
- **Each interview is real** and counts in the monthly limit of their InputLayer plan. One
  run uses one interview, or two if the agent asks again. Say it when you ask for the keys,
  and do not start another run without a reason.
- **The answers are theirs.** Waiting for a person is the point of the demo, so do not
  answer the interview yourself unless they ask.
- **Google Cloud costs money.** Ask before creating a project, deploying or deleting.

## 1. Prepare

```bash
uv --version
.claude/skills/run-expense-demo/scripts/keys.sh
(cd adk-2.0/expense-report && uv run --extra cloud pytest -q)
```

Without `uv`, point to https://docs.astral.sh/uv/ and offer to install it. The tests use a
simulated InputLayer and model: they show that the code runs here, not that the keys work.

The person needs two keys. If one is empty, open `.env` in their editor (`open -t` on macOS,
`xdg-open` on Linux, `notepad` on Windows) and also give its full path, because the file is
hidden. Each value goes right after the `=`, with no spaces or quotes.

- `INPUTLAYER_API_KEY`: sign in or create an account at https://input-layer.com, then
  **Agents** → **Add agent**. The key is shown once.
- `GEMINI_API_KEY`: https://aistudio.google.com/apikey

The webhook secret is only for the cloud. Then stop, wait for them to say that they saved
the file, and check again.

If they asked for Google Cloud, also do the checks of "Project" in
[references/cloud.md](references/cloud.md) now. A missing account or billing is better found
before they spend an interview.

## 2. Pause

```bash
(cd adk-2.0/expense-report && uv run python -m app.main start)
```

It takes about a minute. The agent reads six receipts, finds three problems, creates one
interview and **the process ends**. Give the person:

1. The link of the interview.
2. What to do: they are Dana, the employee. Send the right taxi receipt, correct the hotel
   to the amount of the receipt ($408.00), and say who was at the dinner and why.
3. The full path of the file for the taxi, which is
   `samples/expense-report/to-send/taxi-march-10.png` in the root of the repository. Offer to
   open its folder.
4. Two ideas: a nonsense answer in the dinner makes the agent ask again, and a bad excuse for
   the hotel can make it refuse the expense.

Point out that nothing is running now: the session is in `demo.db`, and they could answer
tomorrow.

## 3. Resume

Start this in the background as soon as they have the link, so that they do not have to come
back and tell you:

```bash
(cd adk-2.0/expense-report && uv run python -m app.main watch)
```

It asks InputLayer every 15 seconds and ends when no interview is waiting. If you cannot run
things in the background, wait for them to say that they answered, and run it then.

Look at its output when something new appears. A new link means that an answer did not solve
the problem: give it to them, and `watch` goes on. When it prints `Report:`, open that page
in their browser and check it against what they answered before you say that it worked.
Then tell them, briefly, what was approved, what was not and why.

If they stop before answering, nothing is lost. Another day, `watch` finds the answers.

## 4. Google Cloud

After the local run, offer the same demo in their Google Cloud project, where InputLayer
calls the agent and nothing runs during the wait. If they accept, or if they asked for the
cloud from the start, follow [references/cloud.md](references/cloud.md). Do the local run
first anyway, because it finds a wrong key in one minute instead of ten.

## When something fails

Read the error and solve it. These are the ones we know:

| What appears | What it is |
|---|---|
| `Set INPUTLAYER_API_KEY in .env` | The key is empty |
| 401 or `unauthorized` from InputLayer | Wrong or expired key. They create another in the agent's **API key** page |
| `API_KEY_INVALID` from Gemini | Wrong key, or one of another Google product |
| 429 from Gemini | The free limit of AI Studio. Wait a minute and run the same command. After they answered, that is `watch`: the answers are safe, and `start` would spend another interview |
| `RateLimited` | Too many calls to InputLayer. `watch` waits by itself |
| The plan has no interviews left | InputLayer limits interviews by month. **Usage** shows it |
| `left to another process` | Another `watch` is resuming that interview. This is the protection working |
| `watch` never ends | An older interview still waits for an answer. Each run in `demo.db` counts |

If the cause is in the code of the demo, show it to the person before changing anything.
