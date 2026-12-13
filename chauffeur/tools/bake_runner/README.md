# PC bake runner

Prerequisites: Windows, Python 3 and Google Chrome. Use an app URL the PC can
open directly (a LAN address, add-on port or Tailscale name), ending in `/`.
Home Assistant ingress URLs do not work.

1. In Chauffeur, open **Settings > Bake runner**, create a token and copy it.
2. Run `powershell -ExecutionPolicy Bypass -File .\install.ps1` once on the PC.
   Enter the app base URL and paste the token at the hidden prompt. The script
   checks the connection, starts the runner and installs **Chauffeur bake runner**
   to start at your next logon. No administrator account is required.

The token is saved in `%LOCALAPPDATA%\ChauffeurBakeRunner\config.json`,
restricted to your Windows account. An optional `chrome` field can specify a
Chrome executable outside the standard installation folders. The runner uses
its own `profile` folder; never sign in to Chauffeur in that profile.
The profile folder also holds the token; `-Purge` removes it.

To check the URL and token without starting Chrome:

```powershell
python "$env:LOCALAPPDATA\ChauffeurBakeRunner\bake_runner.py" --check
```

For one foreground run, stop the Scheduled Task, then use `--once` instead of
`--check`. The dedicated headless Chrome uses the PC GPU and checks for work
every 10 seconds. The page shows progress if opened in a normal tab with the
runner URL; its token is removed from the address bar immediately. A refused
token retries every 60 seconds. After rotating a token, run the installer again
to replace the saved config and restart the task.

Logs rotate at 1 MB in the same directory (`runner.log`, two backups). They
never record the token or Chrome command line. Chrome restarts after exits,
with a delay growing from 10 seconds to five minutes.
Each bake round also builds the neighbourhood, adding build time and memory.

Run `uninstall.ps1` to remove the task and keep your config. Add `-Purge` to
remove the runner's saved config, logs and dedicated profile too.
