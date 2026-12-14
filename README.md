# Experiment harness

A small demo of running Langfuse experiments from an external harness with the SDK experiment runner, so a change to an AI application is validated against a dataset before it ships. It works with Langfuse Cloud or a self-hosted Langfuse.

- `app.py` is the application under test: a support-ticket router that makes one Claude call per ticket. The baseline (`v1`) and the candidate change (`v2`) are two versions of its system prompt. The model is `claude-opus-5-5`; set `ANTHROPIC_MODEL` to use another.
- `experiment.py` holds the task, two item-level evaluators (`category_match` in plain code, `no_false_promise` as a Claude judge), one run-level evaluator (`routing_accuracy`) and the call to `dataset.run_experiment`.
- `harness.py` is the web server: the applet, its Run endpoint and the webhook for Langfuse's own Run button.
- `seed.py` creates the dataset `support-ticket-routing` with 10 items.
- `experiments/ticket_router_gate.py` is the CI gate for `langfuse/experiment-action`: the same experiment with thresholds.
- `static/index.html` is the applet: a Run tab, a How it works tab with pseudo code, an SDK experiment runner tab and a CI/CD tab.

## Set it up

You need Docker, a Langfuse project (Cloud or self-hosted) and an Anthropic API key.

1. Create your settings file and fill in the Langfuse keys, the Langfuse address and the Anthropic key:

   ```bash
   cp .env.example .env
   ```

2. Start the harness:

   ```bash
   docker compose up -d --build
   ```

3. Create the example dataset `support-ticket-routing` (10 items) in your Langfuse project:

   ```bash
   docker compose exec experiment-harness python seed.py
   ```

4. Open <http://localhost:8787>, pick a version and press **Run experiment**. Each run appears in Langfuse under the dataset's experiments.

The harness refuses to start while a required setting is missing; `docker compose logs experiment-harness` names it.

### Settings

| Variable | Required | Purpose |
| --- | --- | --- |
| `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` | yes | API keys of the Langfuse project |
| `LANGFUSE_BASE_URL` | yes | Where the harness reaches Langfuse |
| `ANTHROPIC_API_KEY` | yes | Claude runs the application and the judge |
| `LANGFUSE_PUBLIC_URL` | no | Address your browser uses for Langfuse, if different from `LANGFUSE_BASE_URL` |
| `ANTHROPIC_MODEL` | no | Model to use; default `claude-opus-5-5` |
| `LANGFUSE_WEBHOOK_SECRET` | no | Verify the signature of Langfuse's webhook requests |
| `HARNESS_BIND`, `HARNESS_PORT` | no | Where the applet is published; default `127.0.0.1:8787` |
| `COMPOSE_FILE`, `LANGFUSE_NETWORK` | no | Join a self-hosted Langfuse's Docker network (below) |

### With a self-hosted Langfuse on the same Docker host

Set these in `.env`, so the harness joins Langfuse's Docker network:

```
LANGFUSE_BASE_URL=http://langfuse-web:3000
LANGFUSE_PUBLIC_URL=http://localhost:3000
COMPOSE_FILE=docker-compose.yml:docker-compose.langfuse-network.yml
```

`LANGFUSE_NETWORK` names that network; the default `langfuse_default` matches Langfuse's own `docker-compose.yml`.

### Without Docker

```bash
pip install -r requirements.txt
```

Export the variables from `.env`, then run `python seed.py` and `python harness.py`. The applet is then at <http://localhost:8787>.

## Run it from Langfuse

On the dataset page in Langfuse: **Run experiment** > **via Webhook** > **Configure**.

- URL: the harness address as Langfuse sees it, plus `/webhook/langfuse`
- Default config: `{"app_version": "v2"}`

Langfuse only calls ports 80 and 443 and blocks private addresses.

- **Langfuse Cloud:** the harness needs a public HTTPS address. Put it behind a reverse proxy or tunnel that forwards to the applet port, and set `LANGFUSE_WEBHOOK_SECRET`, because anyone who knows the address can otherwise start runs. The applet itself has no login, so do not expose it wider than you intend.
- **Self-hosted on the same Docker host:** the URL is `http://experiment-harness/webhook/langfuse`, and the Langfuse web container needs `LANGFUSE_WEBHOOK_WHITELISTED_HOST: experiment-harness` in its environment.

To verify request signing, enable it in the trigger form and set the shown secret as `LANGFUSE_WEBHOOK_SECRET` in `.env`, then run `docker compose up -d`. Without that variable the webhook accepts unsigned requests.

## Results

The model's answers vary between runs, so scores can move by an item. On 14 Dec 2026 with `claude-opus-5-5`:

| Version | routing_accuracy | no_false_promise |
| --- | --- | --- |
| v1 | 100% | 90% |
| v2 | 100% | 100% |

A run makes 20 Claude calls: one per ticket for the application and one per ticket for the judge.
