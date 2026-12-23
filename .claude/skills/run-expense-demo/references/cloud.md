# The demo in Google Cloud

Two Cloud Run services, a queue, and the sessions in Agent Platform. The section "Run it in
Google Cloud" of `adk-2.0/expense-report/README.md` has the drawing and the reasons.

Contents: 1. Project · 2. Webhook · 3. Deploy · 4. Run · 5. If nothing happens · 6. Remove

The commands start at the root of the repository. Write the real project id where they say
`PROJECT_ID`: variables may not survive between your commands. `cloud.sh` is
`.claude/skills/run-expense-demo/scripts/cloud.sh`. It calls the private service with the
Google account of the person, and does not show the token.

## 1. Project

These two only read:

```bash
gcloud auth list --filter=status:ACTIVE --format='value(account)'
gcloud billing accounts list --filter=open=true --format='value(name.basename(),displayName)'
```

- No `gcloud`: point to https://cloud.google.com/sdk/docs/install.
- No account: they run `gcloud auth login`, because the sign-in is theirs.
- No open billing account: they create one at https://console.cloud.google.com/billing. The
  demo does not work without it.

Suggest a new project, only for the demo: removing it later is one command, and nothing of
theirs is touched. Choose an id now, such as `inputlayer-adk-demo-` and four random
characters. Then ask, in one message, for a yes to all of this:

- creating the project with that id, and the billing account it will use (let them choose if
  there are several);
- the deploy, whose resources are paid, although a few runs cost very little;
- one or two more InputLayer interviews.

```bash
gcloud projects create PROJECT_ID --name="InputLayer ADK demo"
gcloud billing projects link PROJECT_ID --billing-account=ACCOUNT_ID
```

If they prefer a project that exists, use it, and remember that in step 6. Do not change
their default project: every command here says which one it wants.

## 2. Webhook

```bash
.claude/skills/run-expense-demo/scripts/cloud.sh PROJECT_ID webhook-url
```

The address exists before the service, because it only depends on the project. Suggest
another InputLayer agent for the cloud: the webhook of an agent receives all its interviews,
and the cloud does not have the sessions of this machine. With the same agent, the local demo
stops working well until the webhook is disabled.

The person then, at https://input-layer.com:

1. Creates the agent and puts its key in `.env`. The key of the local agent cannot be seen
   again, so they keep that line with a `#` in front, and bring it back after the cloud run.
   Skip this if they keep the same agent.
2. Opens **Webhook** in that agent and saves the address in **Endpoint URL**.
3. Copies the signing secret to `.env`, as `INPUTLAYER_WEBHOOK_SECRET=...`, without the `#` in
   front. It is shown once, and changing the address creates another.

Open `.env` for them again, wait, and check with `scripts/keys.sh`. The key and the webhook
must be of the same agent.

## 3. Deploy

```bash
adk-2.0/expense-report/deploy.sh PROJECT_ID
```

It takes several minutes: run it in the background, and say what is being created as the
steps appear. It can run again at any time, and continues from what exists. In a new
project, a permission or an API can take a minute to work everywhere, so for an error of this
kind run it once more before you investigate.

If "Webhook (public)" fails because of `--no-invoker-iam-check`, the organization of the
person forbids public services. Only an administrator can allow it: show them the message.

```bash
.claude/skills/run-expense-demo/scripts/cloud.sh PROJECT_ID check
```

## 4. Run

```bash
.claude/skills/run-expense-demo/scripts/cloud.sh PROJECT_ID start
```

After about a minute it returns `session_id` and `interview_url`. Give the link, and the same
instructions of the local run. If it fails, read the logs before trying again, because the
interview may already exist.

Now nothing has to run: both services go down to zero instances some minutes later, however
long the person takes. Asking for the report wakes the agent up, so wait for them to say that
they answered. Then, every 20 seconds:

```bash
.claude/skills/run-expense-demo/scripts/cloud.sh PROJECT_ID report SESSION_ID
```

- **`Report:`** is the finished page, saved in this machine. Open it, and check it against
  what they answered.
- **404** is not yet, and it has the link that waits for an answer. If it is not the link you
  gave, the agent asked again: give them the new one and wait. The session is the same.

Tell them what happened in between: InputLayer called the webhook, the queue called the agent,
and nobody had to start anything.

## 5. If nothing happens

After two or three minutes without a report:

```bash
.claude/skills/run-expense-demo/scripts/cloud.sh PROJECT_ID logs
```

Follow the path and stop at the first part that is wrong. Ignore the 401 and 403 of your own
`check`, by their time.

- **Nothing in the webhook**: the address in InputLayer is missing or is of another project.
- **401 in the webhook**: the secret in `.env` is not the one of this webhook. Fix it and
  deploy again. InputLayer repeats the notice, up to eight times in about 90 minutes.
- **A task that waits in the queue**: the agent failed, and the queue will try again. The
  reason is in the log of the agent.
- **`is not of this agent`** in the agent: the key and the webhook are of different InputLayer
  agents.

The first and the last case do not recover by themselves: the notice of that interview is
lost. Fix the cause, and ask before a new `start`, which uses another interview.

## 6. Remove

When they finish, offer to remove everything, because it is easy to forget.

**A project created for the demo:** confirm the id with them, and then:

```bash
gcloud projects delete PROJECT_ID --quiet
```

Google keeps it recoverable for about 30 days.

**A project that existed before:** deleting it would take their other work too. Read
`deploy.sh` and show them the list of what it created: the services, the queue, the bucket,
the secrets, the service accounts with their roles, and the `expense-report` instance of Agent
Platform. The build also leaves images of `expense-agent` in the `cloud-run-source-deploy`
repository and a `run-sources-...` bucket, which other services of the project may share.
After their yes, delete these by name, and check at the end what is left.

At last, the person opens **Webhook** in their InputLayer agent and clicks **Disable**.
Otherwise each interview of that agent still tries to notify an address that is gone. If they
changed the key in `.env`, remind them to bring the local one back.
