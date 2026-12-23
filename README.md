# Rubric Router

Rubric Router is a FastAPI service for reviewing customer-facing summaries against a source document. It checks each submission against a rubric, then approves it, returns it for rework, or queues it for a person to review.

The default reviewer runs offline with SQLite and needs no API key. The repository includes 60 synthetic submissions so you can try the workflow immediately.

## Run the demo

From the project root, create a Python virtual environment. The Docker image uses Python 3.12.

```sh
python -m venv .venv
```

Activate it with `.\.venv\Scripts\Activate.ps1` in PowerShell or `source .venv/bin/activate` in Bash. Then run

```sh
python -m pip install -r requirements.txt
python -m scripts.run_demo
```

The demo prints route counts, the share sent to people, and how often the reviewer flagged each type of injected mistake. It uses a temporary SQLite database, so the API queue stays separate. Use `python -m scripts.run_demo --limit 5` for a shorter run.

## Try a human review

Start the local API and open [the interactive docs](http://localhost:8000/docs).

```sh
python -m uvicorn app.main:app --reload
```

1. Use **POST** `/submissions` with the JSON below. Save the returned `id` and use it for `{sid}` in the next requests.

   ```json
   {
     "annotator_id": "ann-01",
     "task": "Summarize the refund policy.",
     "source": "Customers can request a refund within 30 days.",
     "response": "Customers can request a refund."
   }
   ```

2. Call **POST** `/submissions/{sid}/ai-review`. The offline reviewer flags the missing number `30` as a major completeness issue.
3. Open **GET** `/queue` to see pending reviews, highest severity first.
4. Use **POST** `/submissions/{sid}/human-review` to record a decision.

   ```json
   {
     "reviewer_id": "rev-1",
     "overall": "major",
     "decision": "rework",
     "note": "Include the 30-day refund deadline."
   }
   ```

5. Check **GET** `/submissions/{sid}` for the updated status and both reviews. **GET** `/metrics` shows route counts, human review share, severity agreement and per-annotator counts.

## How routing works

The rubric covers instruction following, faithfulness, completeness and tone. View it at **GET** `/rubric`. The most severe finding determines the route.

| Severity | Route |
| --- | --- |
| Critical | Return for rework |
| Major | Send to the human review queue |
| Minor | Sample 30% for a human spot check and approve the rest |
| Pass | Sample 10% for a human audit and approve the rest |

Sampling uses the submission ID, so the same ID and severity always give the same route. Small batches can differ from the target percentages.

## Configuration

Local Python commands read variables from the shell. Docker Compose reads `.env` from the project root.

| Variable | Purpose |
| --- | --- |
| `DATABASE_URL` | SQLAlchemy connection URL. Defaults to a local `qc.db` SQLite file. Compose sets it for PostgreSQL. |
| `JUDGE_BACKEND` | Defaults to `heuristic`. Set to `groq` to send the rubric, task, source and response to Groq. |
| `GROQ_API_KEY` | API credential for Groq. Keep it out of version control. |
| `JUDGE_MODEL` | Defaults to `openai/gpt-oss-120b` (GPT-OSS 120B). |

### Use GPT-OSS 120B via Groq

For Compose, set `JUDGE_BACKEND=groq` and fill in `GROQ_API_KEY` in your local `.env`. For a local demo, set both variables in your shell. In PowerShell, enter the key at the hidden prompt.

```powershell
$env:JUDGE_BACKEND = "groq"
$env:GROQ_API_KEY = [System.Net.NetworkCredential]::new("", (Read-Host "Groq API key" -AsSecureString)).Password
python -m scripts.run_demo --limit 1
```

This sends one sample to Groq. Set `JUDGE_BACKEND` back to `heuristic` to resume offline reviews. The reviewer uses [Groq structured outputs](https://console.groq.com/docs/structured-outputs) and checks for one finding per criterion in rubric order. API errors and invalid or incomplete verdicts count as major findings and go to human review.

### Run with PostgreSQL

If you don't have a `.env` file, copy `.env.example` to `.env`. Set `POSTGRES_USER`, `POSTGRES_DB` and a unique `POSTGRES_PASSWORD`. Use letters, digits, underscores or hyphens because Compose inserts these values directly into the database URL.

Stop any local API using port 8000, then run

```sh
docker compose config --quiet
docker compose up --build
```

The API is available at the same [interactive docs](http://localhost:8000/docs) address.

## Project structure

| Path | Responsibility |
| --- | --- |
| `app/main.py` | API endpoints, review queue and metrics |
| `app/judge.py` | Offline checks and Groq integration |
| `rubric.yaml`, `app/rubric.py` | Review criteria, rubric loading and severity ranking |
| `app/routing.py` | Routing and sampling rules |
| `app/db.py` | SQLAlchemy models and database setup |
| `data/`, `scripts/run_demo.py` | Synthetic data, generator and demo runner |
| `tests/` | Pipeline tests and mocked Groq API responses |

## Status and limitations

Run the tests with `python -m pytest -q`.

- The offline reviewer uses bullet counts, numbers and word lists. It can miss an omitted condition that contains no numbers.
- The API accepts one first-pass review and at most one human review per submission. Only queued items accept a human decision.
- The service has no authentication. Use synthetic data in a local development environment.
- The Groq tests use a mock HTTP transport. They do not verify live model availability.

## Credits

Maintainer: Ankit kumar

Licensed under the [MIT License](LICENSE).
