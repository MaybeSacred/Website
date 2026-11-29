# My Personal Website 

Primarily written in F# using Suave.IO as a lightweight server. It also uses Bootstrap

## Parent site styling

The server-rendered site uses **Bootswatch Lux 5.3.8**, based on Bootstrap 5.3.8.
Its theme is vendored at `public/bootstrap.min.css`; `public/site.css` loads
after it. `public/bootstrap.bundle.min.js` contains Bootstrap's JavaScript and
Popper 2, so the parent no longer loads jQuery or standalone Popper.
The shared F# template and experimental page use Bootstrap 5 utility classes
and `data-bs-*` component attributes. The navbar explicitly uses dark color mode.

To refresh the pinned assets (retain their upstream license headers):

```sh
curl --fail --location https://cdn.jsdelivr.net/npm/bootswatch@5.3.8/dist/lux/bootstrap.min.css --output public/bootstrap.min.css
curl --fail --location https://cdn.jsdelivr.net/npm/bootstrap@5.3.8/dist/js/bootstrap.bundle.min.js --output public/bootstrap.bundle.min.js
```

Validate the parent build and desktop/mobile theme behavior:

```sh
dotnet build core/Server/Server.fsproj --no-restore
node core/Server/tests/bootstrap.mjs
```

The browser check uses the Vue project's existing Playwright installation and
Chromium binary, starts an isolated parent server, and stops it after the checks.
It verifies local assets, Lux styling, migrated utilities, and navbar toggling
on server-rendered pages and `/experimental`, plus generated Vue CSS loading
and non-conflicting layout on embedded Smart Home pages.
Vue imports the same vendored Lux stylesheet rather than default Bootstrap.
Build the frontend before deploying: its entry CSS has the stable URL
`/dist/assets/smart-home.css`, loaded by the F# Smart Home page.

The parent header owns the light/dark selector (`public/site-theme.js`), positioned
before the inline search form. It persists the existing `theme` preference,
sets `data-bs-theme` and `data-theme`, and notifies the embedded Vue map through
`site-theme-change`. Sidebar links **Smart Home** and **Smart Home Library** open
`/pi-website` and `/pi-website/libraries`; both URLs serve the Vue entry page.
The Vue entry no longer shows a logo, theme button, or About page; its Map/Graphs
tabs remain within the app.

## Deployment

The scripts use PowerShell 7.3+ and standard OpenSSH (`ssh`/`scp`), not PuTTY.
Run them from any directory. The active deployment consists of:

- F# core in `/var/nginx/core`, listening on loopback port 8080.
- Built Smart Home Vue assets in `/var/nginx/public/dist`, served by nginx at
  `/dist/`; the core renders the containing page at `/pi-website` and its subpaths.
- The Python API in `/var/nginx/data-ingestion-server`, installed into its own
  `.venv` and listening on loopback port 8000.
- nginx forwarding `/api/` unchanged to the Python API's native `/api` routes.
  All frontend database/API requests use `/api/` on the website's origin, including
  image uploads and charts. Direct requests to physical Pi devices still use their
  configured addresses and need the devices' own network/CORS support.
  nginx also forwards unprefixed `/data-ingestion/` requests for the existing Pi
  firmware; point its ingestion hostname/port at the website and port 80 rather
  than exposing backend port 8000.

### One-time server setup (Ubuntu)

Install nginx, the .NET 8 ASP.NET Core runtime, Python 3.13+ with `venv`/`pip`,
Tesseract with English data, and `curl`. Build machines need the .NET SDK, Node
22.12+ (or 20.19+), and PowerShell. PostgreSQL is provisioned **by hand**, not by
these scripts. Create the database/user and grant that user permission to create
and alter tables; the API applies its existing schema migrations at startup.

The default units run as `ubuntu`. Create `/var/nginx` owned by that account,
and give the SSH account sudo access for installing units/nginx config and
restarting services. If using another service account, edit `User=` in both
service files. They use `/usr/bin/dotnet`; adjust that path if necessary.

Create `/etc/website/data-ingestion.env` on the server, owned by root with mode
`600`, containing the connection string (URL-encode any special password characters):

```text
POSTGRES_DSN=postgresql://USER:PASSWORD@127.0.0.1:5432/DATABASE
```

Keep the real file/credentials outside the repository. Ensure nginx's
`sites-enabled/default` links to `sites-available/default`; the scripts update
that default site. Integrate the `/api/` and `/dist/` locations manually if
using a separate HTTPS virtual host rather than this default site.

For a server previously started with the old screen script, stop its `SERVER`
screen session once before the first systemd deployment so port 8080 is free.

### Build, upload, and restart

```powershell
./scripts/deploy.ps1 -IsProd $true -Server ubuntu@YOUR_HOST -IdentityFile ~/.ssh/YOUR_KEY -SkipAquila
```

This publishes core, builds Vue, uploads public assets and Python source (not
local virtualenvs, tests, or caches), installs Python dependencies from
`pyproject.toml`, validates nginx, restarts/enables the two systemd services,
waits for readiness, and checks the public proxy/assets. It fails on build,
upload, install, startup, or health-check errors. Existing backend virtualenv
and model caches are retained. `/api` is part of the backend's routes, including
`/api/docs`, `/api/redoc`, and `/api/openapi.json`; do not set `--root-path /api`
or strip the prefix in nginx/Vite. Generated image URLs include `/api` once.
No database provisioning or database reset is performed.

Omit `-SkipAquila` to also build/copy the existing Haskell binary/static files
(requires Stack and a build host compatible with the target). Aquila startup is
still manual, as before; nginx retains its `/aquila` proxy to port 3000.
The inactive legacy portfolio frontend can be built with
`-BuildLegacyFrontend`; it retains its old Node tooling requirements and is not
needed for Smart Home.

Inspect failures with:

```sh
sudo systemctl status website-core website-data-ingestion
sudo journalctl -u website-data-ingestion -n 100 --no-pager
```

OCR can download model weights on first use and needs adequate memory/disk.
Apple Vision previews remain macOS-only and return HTTP 503 on Linux; the
portable Tesseract/EasyOCR/TrOCR preview is available there. nginx allows
multipart overhead above the API's 10 MiB image limit and waits up to 10 minutes
for OCR. The API currently has no authentication; restrict access separately
if this deployment should not expose its read/write endpoints publicly.

### Local deployment/development

Set `POSTGRES_DSN` in your environment, then run:

```powershell
./scripts/deploy.ps1 -OutDir /YOUR/LOCAL/deployment -SkipAquila
```

This builds/installs locally and starts core/API, printing their PIDs. Stop those
specific processes before running it again; startup rejects occupied ports.
Use nginx with the same proxy locations (adjust the `/dist/` alias to the local
deployment path), or use `npm run dev` in the Vue project: both Vite dev and
preview servers proxy `/api/` to `127.0.0.1:8000`. PostgreSQL remains manual here too.
On Windows, pass `-Python python` if that is the Python 3.13+ executable name.