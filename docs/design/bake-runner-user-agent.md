# Bake runner through the tunnel

The PC bake runner's launcher talks to the app with Python's default `Python-urllib` user agent, which Cloudflare blocks (error 1010), so the tunnel address never works. The launcher now names itself `ChauffeurBakeRunner/1.0`. Chrome's own page requests already pass.

After updating, rerun `install.ps1` on the PC so it uses the new launcher. One piece; v2.499.1130.
