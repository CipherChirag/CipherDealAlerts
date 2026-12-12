# Deal Alert

Deal Alert fetches deals from a JSON API, matches deal titles against configured
keywords, and sends new matches to a Telegram channel.

## Windows setup

Requires Python 3.10 or later. From PowerShell in this project folder:

```powershell
py -3.10 -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
New-Item -ItemType Directory -Force -Path .\data, .\logs
Copy-Item .\config.example.json .\data\config.json
notepad .\data\config.json
```

Fill in the Telegram bot token, channel ID, and a private webhook secret. The
included API client accepts either a plain JSON `{"deals": [...]}` response or
the encrypted response shape used by the ShoppinGenie endpoint shown in the
example. That endpoint came from the supplied notebook and is not documented as
a public API; use it only if your use is permitted, and follow any provider
rate limits. The client requests its first deals page once per monitor run.
Add the bot as an administrator of the destination channel. Do not commit or
share `data/config.json`.

Leave `search_keys` empty for the first check to avoid sending deal alerts.
State files for runtime and daily statistics are created automatically. Test the
API and configuration with:

```powershell
.\venv\Scripts\python.exe monitor.py
```

After confirming the API is returning deals, add the desired title keywords to
`search_keys`. To install/update the repeating monitor and daily report jobs:

```powershell
.\venv\Scripts\python.exe setup_tasks.py
```

On Windows, these are registered in Task Scheduler. The daily report runs at
2:00 PM in the computer's local time zone. The `/freq` bot command updates the
monitor task. On Linux, the same setup script updates the user's crontab.

The Telegram webhook is optional for scheduled deal notifications. It is
required only for receiving bot commands; Telegram needs a publicly reachable
HTTPS webhook URL for that mode.

## Always-on backend deployment

On an always-on host, the FastAPI backend runs the deal monitor on startup and
then waits the configured `frequency` interval (5 minutes by default) after
each check before running again. For local testing on Windows, start it with:

```powershell
.\venv\Scripts\python.exe -m uvicorn webhook:app --host 0.0.0.0 --port 8000
```

On an always-on deployment host, use
`python -m uvicorn webhook:app --host 0.0.0.0 --port $PORT` as the start
command, adjusting for the host's required port syntax. Configure it as a
continuously running web service and expose its HTTPS URL for the Telegram
webhook. Keep exactly one backend instance with one server worker; each process
starts its own monitor scheduler, so multiple instances or workers would
produce duplicate checks and notifications. Do not run `setup_tasks.py` for
the same deployment.

Provide `data/config.json` to the service without committing it, and use
persistent storage for the `data` directory so seen-deal state survives
restarts. The backend scheduler uses the configured `frequency`; `/freq`
updates it while the service is running.

## Vercel Hobby deployment

Vercel discovers the FastAPI application through the root `app.py` entrypoint.
It runs FastAPI as a serverless function, so it cannot keep the in-process
monitor scheduler alive. The app disables that scheduler on Vercel and exposes
a protected `POST /internal/monitor` endpoint for an external scheduler.
Vercel Hobby's own Cron Jobs run only once per day, so use a free external
scheduler such as cron-job.org and configure it to call this endpoint every
five minutes with an `Authorization: Bearer <MONITOR_TRIGGER_SECRET>` header.
On Vercel, change the interval in the external scheduler rather than using
`/freq`. Keep `DEAL_FREQUENCY_MINUTES` aligned with that external interval.

Vercel does not provide durable local files between function runs. Create a
Supabase project and run this in its SQL Editor:

```sql
create table public.app_state (
    key text primary key,
    value jsonb not null
);

alter table public.app_state enable row level security;
grant all on public.app_state to service_role;
```

In Vercel Project Settings > Environment Variables, set these for Production
(and Preview too, if you want preview deployments to work):

- `DEAL_API_URL`: the deals API endpoint.
- `TELEGRAM_BOT_TOKEN`: the bot token.
- `TELEGRAM_CHANNEL_ID`: the destination channel ID.
- `TELEGRAM_WEBHOOK_SECRET`: the Telegram webhook secret.
- `DEAL_FREQUENCY_MINUTES`: `5`.
- `DEAL_SEARCH_KEYS`: comma-separated title keywords.
- `MONITOR_TRIGGER_SECRET`: a long, random secret for the protected scheduled-job endpoints.
- `SUPABASE_URL`: the Supabase project URL.
- `SUPABASE_SECRET_KEY`: the Supabase server-side Secret API key (`sb_secret_…`).
  Keep it server-side and never expose it in browser/client code.

The local JSON config remains supported outside Vercel. On Vercel, config and
API credentials are loaded from environment variables, while JSON state and
keyword changes are stored in the Supabase `app_state` table. Redeploy after
changing credentials. Configure cron-job.org to send a `POST` to
`https://<your-vercel-domain>/internal/monitor` every five minutes and set its
`Authorization` header to `Bearer <MONITOR_TRIGGER_SECRET>`. Create a second
cron-job.org job that sends a daily `POST` to
`https://<your-vercel-domain>/internal/report` with the same authorization
header. Schedule it for 2:01 PM in the `Asia/Kolkata` time zone, one minute
after the monitor's 2:00 PM run, to avoid overlapping the daily statistics
reset with a monitor run. Configure the Telegram webhook to use
`https://<your-vercel-domain>/webhook`. Do not run `setup_tasks.py` for this
deployment.
