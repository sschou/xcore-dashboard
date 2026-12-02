# xcore dashboard

Read-only web page for the telemetry database written by `xcore_service`.
Flask serves the pages, htmx polls small HTML fragments, Chart.js draws
the charts. All assets are vendored in `static/vendor/`, so it works
without internet. There is no authentication; use it on a trusted LAN.

## Run

    XCORE_DB_PATH=/var/lib/xcore/telemetry.db python3 app.py

Open `http://<board-ip>:8080/`.

| Variable | Default |
|---|---|
| `XCORE_DB_PATH` | `/var/lib/xcore/telemetry.db` |
| `DASH_HOST` | `0.0.0.0` |
| `DASH_PORT` | `8080` |

## Using the page

- **Node ID:** type any ID or pick one from the suggestions, then press
  Enter or click Show. An ID with no data in the last 7 days shows an
  error that lists the known nodes. An empty box shows the node that
  reported most recently.
- **Range:** 15m, 1h, 6h, 24h or 7d. Every range ends at the current
  time, so the charts are a sliding window.

## Layout

| Path | Purpose |
|---|---|
| `app.py` | Routes, queries, validation, unit conversion |
| `templates/index.html` | Full page: controls plus three polled panels |
| `templates/partials/` | Fragments that htmx swaps in |
| `static/dash.js` | Draws charts, shows local time, frees old charts |
| `static/vendor/` | htmx 2.0.4, Chart.js 4.4.7, Bootstrap 5.3.3 (CSS only) |
| `xcore-dashboard.service` | systemd unit |

## Adding a feature

1. Add a query function in `app.py` and a route that renders a new
   fragment in `templates/partials/`.
2. In `index.html`, add a `div` with `hx-get` and `hx-trigger="every Ns"`
   that includes the same fragment for the first render.

## Notes

- Samples are averaged into about 300 buckets per chart, so the 7 day
  range stays cheap. A gap in the data shows as a break in the line.
- The list of known nodes is cached for 60 seconds. A node that appears
  later is still accepted when you type its ID.
- If the database does not exist yet, the page says so and keeps
  retrying. `xcore_service` creates the database when it starts.
- The Flask built-in server is used. If it ever needs to be sturdier,
  `python3-waitress` is available in meta-python.

## Development notes

Most of this code was written with AI assistance (Claude). The
architecture and design decisions are mine. The code received a brief
review from me and was tested on a host machine and on the target board
`ATK-DLIMX93`. Treat it as a reference implementation, 
not production-hardened code.

The dashboard has no authentication and is intended for use on a trusted
local network only.

Third-party assets in `static/vendor/` (htmx, Chart.js, Bootstrap) keep
their own licenses, included in `static/vendor/licenses/`.
