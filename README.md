# Deal Alert

Deal Alert fetches deals from a JSON API and matches deal titles against each
subscribed Telegram user's personal keywords. Matching deals are sent privately
to each matching user and posted once to the configured Telegram channel/group.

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
rate limits. Each monitor run requests its first deals page and the separate
ShoppinGenie top-deals feed.
Add the bot as an administrator of the destination channel. Do not commit or
share `data/config.json`.

Users opt in by messaging the bot privately with `/start`; each user's keyword
list starts empty. Users can use `/add keyword`, `/show`, and `/remove keyword`
to manage their own list, or `/stop` to pause alerts. Any user can request the
current curated list in a private chat with `/topdeals`; this command does not
require `/start`. New unique top deals are also posted to the shared destination
on each monitor run, regardless of subscriber keywords. Already-posted top
deals are not repeated. Top-deal entries without a usable product URL are
skipped, so image links are not sent as purchase links. Keyword settings and
delivery deduplication are stored locally in `data/personal_state.json` outside
Vercel. State files for runtime and daily statistics are created automatically.
Personal keywords match case-insensitively when every keyword word appears in
the product title, regardless of order; the words need not be adjacent.
Test the API and configuration with:

```powershell
.\venv\Scripts\python.exe monitor.py
```

After confirming the API is returning deals, subscribe in Telegram and add
keywords from a private chat. To install/update the repeating monitor and daily
report jobs:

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
Supabase project and run the following in its SQL Editor. Keep the existing
`app_state` table for runtime and daily statistics, and add the personal alert
tables:

```sql
create table if not exists public.app_state (
    key text primary key,
    value jsonb not null
);

alter table public.app_state enable row level security;
grant all on public.app_state to service_role;

create table if not exists public.deal_alert_subscribers (
    telegram_user_id bigint primary key,
    chat_id bigint not null,
    is_active boolean not null default true,
    created_at timestamptz not null default now()
);

create index if not exists deal_alert_subscribers_active_idx
    on public.deal_alert_subscribers (telegram_user_id)
    where is_active;

create table if not exists public.deal_alert_keywords (
    telegram_user_id bigint not null
        references public.deal_alert_subscribers (telegram_user_id)
        on delete cascade,
    keyword text not null
        check (char_length(btrim(keyword)) between 1 and 100),
    normalized_keyword text not null,
    primary key (telegram_user_id, normalized_keyword)
);

create table if not exists public.deal_alert_user_deliveries (
    telegram_user_id bigint not null
        references public.deal_alert_subscribers (telegram_user_id)
        on delete cascade,
    product_id text not null,
    sent_at timestamptz not null default now(),
    primary key (telegram_user_id, product_id)
);

create table if not exists public.deal_alert_group_deliveries (
    product_id text primary key,
    sent_at timestamptz not null default now()
);

alter table public.deal_alert_subscribers enable row level security;
alter table public.deal_alert_keywords enable row level security;
alter table public.deal_alert_user_deliveries enable row level security;
alter table public.deal_alert_group_deliveries enable row level security;

grant all on table public.deal_alert_subscribers to service_role;
grant all on table public.deal_alert_keywords to service_role;
grant all on table public.deal_alert_user_deliveries to service_role;
grant all on table public.deal_alert_group_deliveries to service_role;
```

In Vercel Project Settings > Environment Variables, set these for Production
(and Preview too, if you want preview deployments to work):

- `DEAL_API_URL`: the deals API endpoint.
- `TELEGRAM_BOT_TOKEN`: the bot token.
- `TELEGRAM_CHANNEL_ID`: the destination channel ID.
- `TELEGRAM_WEBHOOK_SECRET`: the Telegram webhook secret.
- `DEAL_FREQUENCY_MINUTES`: `5`.
- `MONITOR_TRIGGER_SECRET`: a long, random secret for the protected scheduled-job endpoints.
- `SUPABASE_URL`: the Supabase project URL.
- `SUPABASE_SECRET_KEY`: the Supabase server-side Secret API key (`sb_secret_…`).
  Keep it server-side and never expose it in browser/client code.

The local JSON config remains supported outside Vercel. On Vercel, credentials
are loaded from environment variables. Runtime/report state is stored in
`app_state`; subscribers, personal keywords, and sent-deal deduplication use
the dedicated tables above. The old shared `DEAL_SEARCH_KEYS` list is no longer
used or migrated. New subscribers start with an empty list and must add their
own keywords. Each deal matching at least one subscriber is sent to every
matching user's private chat and posted once to `TELEGRAM_CHANNEL_ID`. The
ShoppinGenie top-deals feed is also fetched on every monitor run; each unique
top-deal entry is posted to the destination independently of subscriber
keywords, and `/topdeals` returns the current unique list in a private chat.
Entries without an HTTP(S) product URL are filtered out.
Subscribers must send `/start` to the bot in a private chat before the bot can
DM them. Redeploy after changing credentials. Configure cron-job.org to send a
`POST` to
`https://<your-vercel-domain>/internal/monitor` every five minutes and set its
`Authorization` header to `Bearer <MONITOR_TRIGGER_SECRET>`. Create a second
cron-job.org job that sends a daily `POST` to
`https://<your-vercel-domain>/internal/report` with the same authorization
header. Schedule it for 2:01 PM in the `Asia/Kolkata` time zone, one minute
after the monitor's 2:00 PM run, to avoid overlapping the daily statistics
reset with a monitor run. Configure the Telegram webhook to use
`https://<your-vercel-domain>/webhook`. Do not run `setup_tasks.py` for this
deployment.
