# Automation (n8n)

| Workflow | When | What |
|---|---|---|
| `weekly_report.json` | Monday 08:00 | `POST /run-weekly`, then mails the report |
| `daily_alerts.json` | Tuesday to Saturday 08:00 | `POST /run-daily-alerts`, mails only if something is critical |

If the run fails, a short "failed" mail goes out instead, so silence never hides a problem.

## Setup with Docker

`scripts/docker-up.ps1` starts n8n at http://localhost:5678 and imports both workflows on its first start, already
pointed at the analyst container (`http://app:8000`). Create the n8n owner account, then do steps 4 and 5 below.
The n8n login, credentials and workflow changes are kept in the `n8n_data` Docker volume.

## Setup without Docker

1. Start the analyst service and leave the window open: `uv run python -m analyst.api`
   (http://127.0.0.1:8000 only shows that it is running; you work in n8n)
2. Install n8n once with `npm install -g n8n` (Node 24 or later). Start it in a second window with `n8n`, then open http://localhost:5678
3. Create a workflow, then **⋯ → Import from File** and choose `weekly_report.json`. Repeat for `daily_alerts.json`.
4. In each mail node: choose your Gmail credential and replace `REPLACE_WITH_YOUR_TEST_ADDRESS` with your own test address.
   The Gmail credential needs your own Google Cloud OAuth client (Web application, redirect URI copied from n8n)
   and the **Gmail API enabled** in that project; without it the mail node fails with "Forbidden".
5. Press **Execute workflow** once to test, then activate the workflow.

Both windows must be running at 08:00; a missed run is not repeated.

Do not commit a workflow exported from n8n after step 4: it contains your address. The files here are the clean version.
The service has no login and therefore listens on this computer only. With only n8n in Docker and the service
installed on Windows, `127.0.0.1` in the "Run analyst" node would point to the n8n container itself; use the full
Docker setup above, or install n8n with npm.
