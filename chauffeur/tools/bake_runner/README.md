# PC bake runner

Prerequisites: Windows, Python 3 and Google Chrome. Use an app URL the PC can
open directly (a LAN address, add-on port or Tailscale name), ending in `/`.
Home Assistant ingress URLs do not work.

1. In Chauffeur, open **Settings > Bake runner**, create a token and copy it.
2. Run `powershell -ExecutionPolicy Bypass -File .\install.ps1` once on the PC.
   Enter the app base URL and paste the token at the hidden prompt. The script
   checks the connection, installs **Chauffeur bake runner** to start at your
   next logon, then starts it. No administrator account is required.

The token is saved in `%LOCALAPPDATA%\ChauffeurBakeRunner\config.json`,
restricted to your Windows account. An optional `chrome` field can specify a
Chrome executable outside the standard installation folders. The runner uses
its own `profile` folder; never sign in to Chauffeur in that profile.
The profile folder holds the runner's session cookie; the token is only in
`config.json`. `-Purge` removes both.

To check the URL and token without starting Chrome:

```powershell
python "$env:LOCALAPPDATA\ChauffeurBakeRunner\bake_runner.py" --check
```

For one foreground run, stop the Scheduled Task, then use `--once` instead of
`--check`. The dedicated headless Chrome uses the PC GPU and checks for work
every 10 seconds. The page cannot be opened by hand: only the launcher can mint
its one-time code. Read progress from the editor or from `runner.log`. A refused
token retries every 60 seconds. After rotating a token, run the installer again
to replace the saved config and restart the task.

After updating Chauffeur, run install.ps1 again so the PC uses the new launcher.

To collect the last 20 panel measurements, newest first, using the saved config:

```powershell
python "$env:LOCALAPPDATA\ChauffeurBakeRunner\bake_runner.py" --panel-tests
```

This prints JSON and exits. It neither starts Chrome nor stops the running
runner's Chrome. The runner credential can read these measurements, not write
them. On the wall open `/house/twin?tier=baked&paneltest=1` (or `tier=low`).
The viewer saves before and after each stage, including the active stage if its
graphics context is lost. A missing room or baked lamp is recorded as skipped.
Heap memory and GPU timings are null when the browser does not expose them.
An interrupted run remains at its last saved step. After a Baked graphics crash,
the viewer switches to Low for the browser session; the standalone house page
reloads on Low within 15 seconds. Choosing Baked in the quality menu tries it
again. No real lamp is changed.

Baked lighting also needs Blender 5.3 or newer and a GPU available through
Cycles OptiX. The installer checks Program Files and asks for the Blender path
if it cannot find a supported version. Press Enter to skip and keep baking
lightmaps. You can also set the optional `blender` path in `config.json`.
The PC runs Blender in the background and sends the packed lighting to the app.
A full house bake can take 45 to 90 minutes, and lightmap jobs wait while it runs.
Temporary bake files live in `work`. After a failure the most recent
`work\bake-details.json` can help diagnose the bake and stays on the PC.

Logs rotate at 1 MB in the same directory (`runner.log`, two backups). They
never record the token or Chrome command line. Chrome restarts after exits,
with a delay growing from 10 seconds to five minutes.
Each bake round also builds the neighbourhood, adding build time and memory.

Run `uninstall.ps1` to remove the task and keep your config. Add `-Purge` to
remove the runner's saved config, logs, work files and dedicated profile too.
