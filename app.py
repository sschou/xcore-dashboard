"""Local dashboard for the xcore telemetry database (read-only).

Run:  XCORE_DB_PATH=/var/lib/xcore/telemetry.db python3 app.py
Open: http://<board-ip>:8080/
"""
import os
import re
import sqlite3
import threading
import time

from flask import Flask, render_template, request

DB_PATH = os.environ.get("XCORE_DB_PATH", "/var/lib/xcore/telemetry.db")
HOST = os.environ.get("DASH_HOST", "0.0.0.0")
PORT = int(os.environ.get("DASH_PORT", "8080"))

# range name -> (seconds, chart refresh seconds). Longer ranges scan more
# rows, so they refresh less often.
RANGES = {
    "15m": (15 * 60, 5),
    "1h": (60 * 60, 10),
    "6h": (6 * 60 * 60, 30),
    "24h": (24 * 60 * 60, 60),
    "7d": (7 * 24 * 60 * 60, 300),
}
DEFAULT_RANGE = "1h"
MAX_RANGE_S = max(seconds for seconds, _ in RANGES.values())
NODE_ID_MAX = 0xFFFFFFFF   # node_id is a uint32 in report.proto

NODE_LIST_TTL_S = 60    # how long the list of known nodes is reused
CHART_POINTS = 300      # buckets per chart, whatever the range
RECENT_ROWS = 20
STALE_AFTER_S = 10      # latest sample older than this is flagged

app = Flask(__name__)


# ---- Database ------------------------------------------------------

def query(sql, params=()):
    """Run one read-only query on a fresh connection.

    The service writes in WAL mode, so a reader never blocks it.
    """
    conn = sqlite3.connect("file:%s?mode=ro" % DB_PATH, uri=True, timeout=2.0)
    try:
        conn.row_factory = sqlite3.Row
        return conn.execute(sql, params).fetchall()
    finally:
        conn.close()


def now_ms():
    return int(time.time() * 1000)


_nodes_cache = {"at": None, "nodes": []}
_nodes_lock = threading.Lock()


def known_nodes(refresh=False):
    """Node IDs that have data within the longest range, sorted.

    The scan reads up to 7 days of rows, so the result is reused for
    NODE_LIST_TTL_S. Callers that must not miss a node that just
    appeared pass refresh=True.
    """
    with _nodes_lock:
        age = (None if _nodes_cache["at"] is None
               else time.monotonic() - _nodes_cache["at"])
        if refresh or age is None or age > NODE_LIST_TTL_S:
            rows = query("SELECT DISTINCT node_id FROM telemetry "
                         "WHERE board_time_ms >= ? ORDER BY node_id",
                         (now_ms() - MAX_RANGE_S * 1000,))
            _nodes_cache["nodes"] = [r["node_id"] for r in rows]
            _nodes_cache["at"] = time.monotonic()
        return list(_nodes_cache["nodes"])


def view_args():
    """Validated node and range from the query string.

    Returns a dict. "node" is None when there is nothing to show, and
    "node_error" then says why (or is None for an empty database).
    "node_text" is what the text box displays.
    """
    nodes = known_nodes()
    raw = request.args.get("node", "").strip()
    node = None
    error = None

    if raw == "":
        # No ID given: show the node that reported most recently.
        newest = query("SELECT node_id FROM telemetry ORDER BY id DESC LIMIT 1")
        if newest:
            node = newest[0]["node_id"]
            raw = str(node)
    elif re.fullmatch(r"[0-9]{1,10}", raw) is None or int(raw) > NODE_ID_MAX:
        error = "Node ID must be a whole number from 0 to %d." % NODE_ID_MAX
    else:
        candidate = int(raw)
        if candidate not in nodes:
            nodes = known_nodes(refresh=True)   # a new node may have appeared
        if candidate in nodes:
            node = candidate
        else:
            error = "Node %d has no data in the last %d days." % (
                candidate, MAX_RANGE_S // 86400)
            if nodes:
                error += " Known nodes: %s%s." % (
                    ", ".join(str(n) for n in nodes[:20]),
                    ", ..." if len(nodes) > 20 else "")

    range_name = request.args.get("range", DEFAULT_RANGE)
    if range_name not in RANGES:
        range_name = DEFAULT_RANGE

    return {"nodes": nodes, "node": node, "node_text": raw,
            "node_error": error, "range_name": range_name}


def latest_row(node):
    rows = query("SELECT * FROM telemetry WHERE node_id = ? "
                 "ORDER BY id DESC LIMIT 1", (node,))
    return rows[0] if rows else None


def recent_rows(node):
    return query("SELECT * FROM telemetry WHERE node_id = ? "
                 "ORDER BY id DESC LIMIT ?", (node, RECENT_ROWS))


def chart_series(node, range_name):
    """Averaged buckets, with a null where a sensor outage leaves a gap."""
    span_s = RANGES[range_name][0]
    span_ms = span_s * 1000
    bucket_ms = max(1000, span_ms // CHART_POINTS)

    rows = query(
        "SELECT (board_time_ms / ?1) * ?1 AS t,"
        "       AVG(temperature_mc)  / 1000.0 AS temp,"
        "       AVG(pressure_pa_x10) / 1000.0 AS pres,"
        "       AVG(humidity_mrh)    / 1000.0 AS hum "
        "FROM telemetry WHERE node_id = ?2 AND board_time_ms >= ?3 "
        "GROUP BY t ORDER BY t",
        (bucket_ms, node, now_ms() - span_ms))

    series = {"temp": [], "pres": [], "hum": []}
    prev_t = None
    for r in rows:
        if prev_t is not None and r["t"] - prev_t > 3 * bucket_ms:
            for key in series:
                series[key].append({"x": prev_t + bucket_ms, "y": None})
        for key in series:
            series[key].append({"x": r["t"], "y": round(r[key], 2)})
        prev_t = r["t"]

    return series, span_ms, len(rows)


# ---- Pages ---------------------------------------------------------

@app.route("/")
def index():
    v = view_args()
    node, range_name = v["node"], v["range_name"]
    return render_template("index.html", ranges=list(RANGES),
                           refresh=RANGES[range_name][1],
                           **v,
                           **latest_context(node),
                           **charts_context(node, range_name),
                           **recent_context(node))


# ---- htmx fragments (polled) ---------------------------------------

def latest_context(node):
    row = latest_row(node) if node is not None else None
    age_s = None
    if row is not None:
        age_s = max(0, (now_ms() - row["board_time_ms"]) // 1000)
    return {"latest": row, "age_s": age_s, "stale_after": STALE_AFTER_S}


def charts_context(node, range_name):
    if node is None:
        return {"series": None, "span_ms": 0, "points": 0}
    series, span_ms, points = chart_series(node, range_name)
    return {"series": series, "span_ms": span_ms, "points": points}


def recent_context(node):
    return {"recent": recent_rows(node) if node is not None else []}


def bad_node(v):
    """Fragment for a polled URL whose node is not valid."""
    return render_template("partials/notice.html", message=v["node_error"])


@app.route("/partials/latest")
def partial_latest():
    v = view_args()
    if v["node_error"]:
        return bad_node(v)
    return render_template("partials/latest.html", **latest_context(v["node"]))


@app.route("/partials/charts")
def partial_charts():
    v = view_args()
    if v["node_error"]:
        return bad_node(v)
    return render_template("partials/charts.html",
                           **charts_context(v["node"], v["range_name"]))


@app.route("/partials/recent")
def partial_recent():
    v = view_args()
    if v["node_error"]:
        return bad_node(v)
    return render_template("partials/recent.html", **recent_context(v["node"]))


# ---- Errors --------------------------------------------------------

@app.errorhandler(sqlite3.Error)
def database_error(err):
    # Status 200 on purpose: htmx does not swap error responses, and the
    # next poll recovers by itself once the database is available.
    template = ("partials/error.html" if request.headers.get("HX-Request")
                else "error.html")
    return render_template(template, message=str(err), path=DB_PATH)


if __name__ == "__main__":
    app.run(host=HOST, port=PORT, threaded=True)
