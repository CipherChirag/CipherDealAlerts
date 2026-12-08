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
