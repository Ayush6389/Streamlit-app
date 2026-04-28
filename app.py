"""
app.py — Reddit Community Intelligence System (Dash frontend)
All heavy analysis is delegated to backend.py (FastAPI on port 8000).
The Dash app itself only handles routing, layout, and thin HTTP calls.

Architecture:
  browser → Dash (port 8050) → FastAPI backend (port 8000)

OOM fix: large TSV files are NEVER loaded into the browser.
  - "File Path" input  → server reads file directly (zero browser RAM)
  - dcc.Upload         → chunked POST to /api/upload-tsv (no base64)
"""

import json, os, warnings
import httpx
import plotly.graph_objects as go
import dash
from dash import dcc, html, Input, Output, State, callback_context, no_update
from dash.exceptions import PreventUpdate

from dash_pages import landing, dashboard

warnings.filterwarnings("ignore")

# ── Config ───────────────────────────────────────────────────────────────────
API_BASE = os.environ.get("API_BASE", "http://localhost:8000")
MAX_UPLOAD_MB = 50   # warn user for uploads > this in the UI


# ── App ──────────────────────────────────────────────────────────────────────
app = dash.Dash(
    __name__,
    suppress_callback_exceptions=True,
    title="Reddit Community Intelligence System",
)
server = app.server  # expose Flask server for gunicorn

app.index_string = """
<!DOCTYPE html>
<html lang="en">
<head>
  {%metas%}
  <title>{%title%}</title>
  {%favicon%}
  {%css%}
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
</head>
<body>
  {%app_entry%}
  <footer>{%config%}{%scripts%}{%renderer%}</footer>
</body>
</html>
"""

app.layout = html.Div([
    dcc.Location(id="url", refresh=False),
    dcc.Store(id="nav-signal", data="home"),
    dcc.Store(id="api-base-store", data=API_BASE),

    # ── NAVBAR ──────────────────────────────────────────────────────────────
    html.Nav(className="nav-bar", children=[
        html.Div(className="nav-logo", children=[
            "Reddit", html.Span("Graph"), "AI"
        ]),
        html.Div(className="nav-links", children=[
            html.Span("Home",      id="nav-home",      className="nav-link", n_clicks=0),
            html.Span("Dashboard", id="nav-dashboard", className="nav-link", n_clicks=0),
            html.Span("API Docs",  id="nav-api",       className="nav-link", n_clicks=0),
        ]),
        html.Button("Launch Dashboard", id="nav-launch-btn",
                    className="nav-cta", n_clicks=0),
    ]),

    # ── CONTENT ─────────────────────────────────────────────────────────────
    html.Div(id="page-content"),
])


# ──────────────────────────────────────────────────────────────────────────────
#  ROUTING
# ──────────────────────────────────────────────────────────────────────────────
@app.callback(
    Output("page-content", "children"),
    Output("url",           "pathname"),
    Input("url",             "pathname"),
    Input("nav-home",        "n_clicks"),
    Input("nav-dashboard",   "n_clicks"),
    Input("nav-launch-btn",  "n_clicks"),
    Input("nav-signal",      "data"),
)
def route(pathname, _h, _d, _l, nav_signal):
    ctx  = callback_context
    trig = ctx.triggered[0]["prop_id"].split(".")[0] if ctx.triggered else "url"

    go_dash = (
        trig in ("nav-dashboard", "nav-launch-btn")
        or (trig == "nav-signal" and nav_signal == "dashboard")
        or pathname == "/dashboard"
    )
    if go_dash:
        return dashboard.layout(), "/dashboard"
    return landing.layout(), "/"


# ──────────────────────────────────────────────────────────────────────────────
#  DATA LOADING  — calls /api/load-demo or /api/load-path
# ──────────────────────────────────────────────────────────────────────────────
@app.callback(
    Output("upload-status",     "children"),
    Output("data-source-label", "children"),
    Output("load-status-store", "data"),    # "loaded" | "idle"
    Input("load-demo-btn",      "n_clicks"),
    Input("load-path-btn",      "n_clicks"),
    State("file-path-input",    "value"),
    State("max-edges-input",    "value"),
    State("api-base-store",     "data"),
    prevent_initial_call=True,
)
def load_data(demo_clicks, path_clicks, file_path, max_edges, api_base):
    ctx  = callback_context
    trig = ctx.triggered[0]["prop_id"].split(".")[0]

    try:
        if trig == "load-demo-btn":
            r = httpx.post(f"{api_base}/api/load-demo", timeout=30)
            r.raise_for_status()
            d = r.json()
            return (
                html.Div(d["message"], className="alert-success"),
                f"Built-in demo · {d['nodes']} subreddits · {d['edges']} edges",
                "loaded",
            )

        elif trig == "load-path-btn":
            if not file_path or not file_path.strip():
                return (
                    html.Div("Enter a file path first.", className="alert-error"),
                    no_update, "idle",
                )
            max_e = int(max_edges) if max_edges else 5000
            r = httpx.post(
                f"{api_base}/api/load-path",
                json={"path": file_path.strip(), "max_edges": max_e},
                timeout=120,   # large files take time
            )
            r.raise_for_status()
            d = r.json()
            return (
                html.Div(d["message"], className="alert-success"),
                f"{d['source']} · {d['nodes']} nodes · {d['edges']} edges · {d['file_size_mb']} MB",
                "loaded",
            )

    except httpx.HTTPStatusError as e:
        detail = e.response.json().get("detail", str(e))
        return (html.Div(f"Error: {detail}", className="alert-error"), no_update, "idle")
    except httpx.ConnectError:
        return (
            html.Div("Cannot reach API server. Is backend.py running on port 8000?",
                     className="alert-error"),
            no_update, "idle",
        )
    except Exception as e:
        return (html.Div(f"Unexpected error: {e}", className="alert-error"), no_update, "idle")

    raise PreventUpdate


# ──────────────────────────────────────────────────────────────────────────────
#  CHUNKED TSV UPLOAD  — posts raw bytes to /api/upload-tsv (no base64 OOM)
# ──────────────────────────────────────────────────────────────────────────────
@app.callback(
    Output("upload-status",     "children", allow_duplicate=True),
    Output("data-source-label", "children", allow_duplicate=True),
    Output("load-status-store", "data",     allow_duplicate=True),
    Input("snap-upload",        "contents"),
    State("snap-upload",        "filename"),
    State("max-edges-input",    "value"),
    State("api-base-store",     "data"),
    prevent_initial_call=True,
)
def handle_upload(contents, filename, max_edges, api_base):
    """
    For the browser upload path, we still receive base64 but immediately
    decode + stream it to the FastAPI server — avoiding the full-file DOM hold.
    The real fix is the file-path input for large files.
    """
    if not contents:
        raise PreventUpdate

    # Warn for large files immediately
    approx_mb = len(contents) * 0.75 / 1e6  # base64 overhead correction
    if approx_mb > 200:
        return (
            html.Div(
                [
                    html.Strong("File is too large for browser upload. "),
                    "Use the 'Local File Path' tab instead — paste the full path "
                    "to the TSV file and the server will read it directly.",
                ],
                className="alert-error",
            ),
            no_update, "idle",
        )

    import base64, io
    _type, b64 = contents.split(",", 1)
    raw_bytes   = base64.b64decode(b64)
    max_e       = int(max_edges) if max_edges else 5000

    try:
        r = httpx.post(
            f"{api_base}/api/upload-tsv",
            files={"file": (filename, io.BytesIO(raw_bytes), "text/tab-separated-values")},
            params={"max_edges": max_e},
            timeout=120,
        )
        r.raise_for_status()
        d = r.json()
        return (
            html.Div(d["message"], className="alert-success"),
            f"{d['source']} · {d['nodes']} nodes · {d['edges']} edges",
            "loaded",
        )
    except httpx.HTTPStatusError as e:
        detail = e.response.json().get("detail", str(e))
        return (html.Div(f"Upload error: {detail}", className="alert-error"), no_update, "idle")
    except Exception as e:
        return (html.Div(f"Upload failed: {e}", className="alert-error"), no_update, "idle")


# ──────────────────────────────────────────────────────────────────────────────
#  RUN ANALYSIS
# ──────────────────────────────────────────────────────────────────────────────
@app.callback(
    # KPIs
    Output("kpi-nodes",       "children"),
    Output("kpi-edges",       "children"),
    Output("kpi-communities", "children"),
    Output("kpi-largest",     "children"),
    Output("kpi-density",     "children"),
    Output("kpi-clustering",  "children"),
    # Charts
    Output("community-bar-chart", "figure"),
    Output("community-pie-chart", "figure"),
    # Graph
    Output("network-graph", "elements"),
    Output("network-graph", "layout"),
    # Influence + sim
    Output("influence-list",   "children"),
    Output("sim-node-select",  "options"),
    # loader
    Output("loader-target", "children"),
    Input("run-analysis-btn",    "n_clicks"),
    State("algo-select",         "value"),
    State("max-nodes-slider",    "value"),
    State("graph-layout-select", "value"),
    State("api-base-store",      "data"),
    prevent_initial_call=True,
)
def run_analysis(n_clicks, algo, max_nodes, graph_layout, api_base):
    empty_fig = _empty_fig("Load data first, then click Run Analysis")

    try:
        # 1 — Run algorithm
        r = httpx.post(f"{api_base}/api/analyze",
                       json={"algorithm": algo}, timeout=120)
        r.raise_for_status()
        stats = r.json()

        # 2 — Get Cytoscape elements
        r2 = httpx.get(f"{api_base}/api/graph-elements",
                       params={"max_nodes": int(max_nodes)}, timeout=60)
        r2.raise_for_status()
        elements = r2.json()["elements"]

        # 3 — Node list for dropdown
        r3 = httpx.get(f"{api_base}/api/nodes", timeout=30)
        r3.raise_for_status()
        nodes = r3.json()["nodes"]

    except httpx.ConnectError:
        msg = "Cannot reach backend. Is backend.py running?"
        return ("—","—","—","—","—","—",
                _empty_fig(msg), _empty_fig(msg),
                [], {"name": "cose"},
                html.Div(msg, className="alert-error"),
                [], "")
    except httpx.HTTPStatusError as e:
        detail = e.response.json().get("detail", str(e))
        return ("—","—","—","—","—","—",
                _empty_fig(detail), _empty_fig(detail),
                [], {"name": "cose"},
                html.Div(detail, className="alert-error"),
                [], "")

    # ── KPIs ──
    kpi_nodes  = f"{stats['nodes']:,}"
    kpi_edges  = f"{stats['edges']:,}"
    kpi_comms  = str(stats["communities"])
    kpi_large  = str(stats["largest_size"])
    kpi_dens   = str(stats["density"])
    kpi_clust  = str(stats["avg_clustering"])

    # ── Bar chart ──
    from utils.graph_engine import PALETTE
    comm_sizes = stats["community_sizes"]
    top10  = sorted(comm_sizes.items(), key=lambda x: x[1], reverse=True)[:10]
    labels = [f"Cluster {k}" for k, _ in top10]
    values = [v for _, v in top10]
    colors = [PALETTE[int(k) % len(PALETTE)] for k, _ in top10]

    bar_layout = _dark_layout()
    bar_layout["xaxis_title"] = "Number of Nodes"
    bar_layout["yaxis"] = dict(autorange="reversed",
                               gridcolor="rgba(255,255,255,0.05)", zeroline=False)
    bar_layout["bargap"] = 0.3
    bar_fig = go.Figure(go.Bar(
        x=values, y=labels, orientation="h", marker_color=colors,
        text=[str(v) for v in values], textposition="auto",
        hovertemplate="<b>%{y}</b><br>Nodes: %{x}<extra></extra>",
    ))
    bar_fig.update_layout(**bar_layout)

    # ── Pie chart ──
    pie_layout = _dark_layout()
    pie_layout["showlegend"] = False
    pie_fig = go.Figure(go.Pie(
        labels=labels, values=values, marker_colors=colors, hole=0.45,
        textinfo="percent+label",
        hovertemplate="<b>%{label}</b><br>%{value} nodes (%{percent})<extra></extra>",
    ))
    pie_fig.update_layout(**pie_layout)

    # ── Cytoscape layout ──
    cy_layout = {"name": graph_layout, "animate": True, "animationDuration": 600,
                 "nodeRepulsion": 6000, "idealEdgeLength": 80, "gravity": 1.2}

    # ── Influence list ──
    centrality = stats.get("centrality", [])
    influence  = _build_influence_list(centrality)

    # ── Sim dropdown ──
    sim_opts = [{"label": n, "value": n} for n in nodes]

    return (kpi_nodes, kpi_edges, kpi_comms, kpi_large, kpi_dens, kpi_clust,
            bar_fig, pie_fig, elements, cy_layout, influence, sim_opts, "")


# ──────────────────────────────────────────────────────────────────────────────
#  NODE CLICK TOOLTIP
# ──────────────────────────────────────────────────────────────────────────────
@app.callback(
    Output("selected-node-info", "children"),
    Input("network-graph", "tapNodeData"),
    prevent_initial_call=True,
)
def show_node_info(node_data):
    if not node_data:
        raise PreventUpdate
    return html.Div([
        html.Div(f"r/{node_data['id']}",
                 style={"fontWeight": "700", "color": "#fff", "fontSize": "14px"}),
        html.Div(f"Community: {node_data.get('community', '?')}",
                 style={"color": "#94A3B8", "fontSize": "12px"}),
        html.Div(f"Degree: {node_data.get('degree', '?')}",
                 style={"color": "#94A3B8", "fontSize": "12px"}),
    ])


# ──────────────────────────────────────────────────────────────────────────────
#  SIMULATION
# ──────────────────────────────────────────────────────────────────────────────
@app.callback(
    Output("sim-result", "children"),
    Input("sim-run-btn",     "n_clicks"),
    State("sim-node-select", "value"),
    State("api-base-store",  "data"),
    prevent_initial_call=True,
)
def run_simulation(n_clicks, node, api_base):
    if not node:
        return html.Div("Select a node first.", className="alert-info")

    try:
        r = httpx.post(f"{api_base}/api/simulate",
                       json={"node": node}, timeout=60)
        r.raise_for_status()
        res = r.json()
    except httpx.ConnectError:
        return html.Div("Backend not reachable.", className="alert-error")
    except httpx.HTTPStatusError as e:
        return html.Div(e.response.json().get("detail", str(e)), className="alert-error")

    def _cls(d):
        return "sim-cell neg" if d < 0 else ("sim-cell pos" if d > 0 else "sim-cell")

    delta_edges = res["new_edges"] - res["old_edges"]
    delta_comms = res["new_communities"] - res["old_communities"]
    delta_large = res["new_largest"] - res["old_largest"]

    return html.Div([
        html.Div(
            f"Removed r/{node} (had {res['neighbour_count']} connections)",
            className="alert-info", style={"marginBottom": "12px"},
        ),
        html.Div(className="sim-result", children=[
            html.Div(className="sim-cell", children=[
                html.Div("Nodes remaining",    className="sim-cell-label"),
                html.Div(f"{res['new_nodes']:,}", className="sim-cell-val"),
            ]),
            html.Div(className=_cls(delta_edges), children=[
                html.Div("Edges removed",      className="sim-cell-label"),
                html.Div(str(abs(delta_edges)), className="sim-cell-val"),
            ]),
            html.Div(className="sim-cell", children=[
                html.Div("Communities before", className="sim-cell-label"),
                html.Div(str(res["old_communities"]), className="sim-cell-val"),
            ]),
            html.Div(className=_cls(delta_comms), children=[
                html.Div("Communities after",  className="sim-cell-label"),
                html.Div(str(res["new_communities"]), className="sim-cell-val"),
            ]),
            html.Div(className="sim-cell", children=[
                html.Div("Largest before",     className="sim-cell-label"),
                html.Div(str(res["old_largest"]), className="sim-cell-val"),
            ]),
            html.Div(className=_cls(delta_large), children=[
                html.Div("Largest after",      className="sim-cell-label"),
                html.Div(str(res["new_largest"]), className="sim-cell-val"),
            ]),
        ]),
        html.Div(
            "Neighbours: " + ", ".join(res["neighbours"][:8])
            + ("…" if len(res["neighbours"]) > 8 else ""),
            style={"fontSize": "11px", "color": "#475569", "marginTop": "10px"},
        ),
    ])


# ──────────────────────────────────────────────────────────────────────────────
#  API STATUS BADGE
# ──────────────────────────────────────────────────────────────────────────────
@app.callback(
    Output("api-status-badge", "children"),
    Output("api-status-badge", "style"),
    Input("api-health-interval", "n_intervals"),
    State("api-base-store",      "data"),
)
def check_api_health(_, api_base):
    try:
        r = httpx.get(f"{api_base}/health", timeout=3)
        if r.status_code == 200 and r.json().get("status") == "ok":
            graph_loaded = r.json().get("graph_loaded", False)
            label = "API Online" + (" · Graph Loaded" if graph_loaded else "")
            return label, {
                "background": "rgba(16,185,129,0.15)",
                "border": "1px solid rgba(16,185,129,0.4)",
                "borderRadius": "6px", "padding": "4px 10px",
                "fontSize": "11px", "fontWeight": "600",
                "color": "#6EE7B7",
            }
    except Exception:
        pass
    return "API Offline", {
        "background": "rgba(239,68,68,0.15)",
        "border": "1px solid rgba(239,68,68,0.4)",
        "borderRadius": "6px", "padding": "4px 10px",
        "fontSize": "11px", "fontWeight": "600",
        "color": "#FCA5A5",
    }


# ──────────────────────────────────────────────────────────────────────────────
#  HELPERS
# ──────────────────────────────────────────────────────────────────────────────
def _dark_layout() -> dict:
    return dict(
        plot_bgcolor  = "#131F38",
        paper_bgcolor = "#131F38",
        font          = dict(color="#E2E8F0", family="Inter, sans-serif", size=12),
        margin        = dict(l=8, r=8, t=8, b=8),
        xaxis         = dict(gridcolor="rgba(255,255,255,0.05)", zeroline=False),
        yaxis         = dict(gridcolor="rgba(255,255,255,0.05)", zeroline=False),
    )


def _empty_fig(msg: str = "") -> go.Figure:
    fig = go.Figure()
    fig.update_layout(
        **_dark_layout(),
        annotations=[dict(text=msg, showarrow=False, x=0.5, y=0.5,
                          xref="paper", yref="paper",
                          font=dict(color="#475569", size=13))],
    )
    return fig


def _build_influence_list(centrality: list) -> html.Ul:
    if not centrality:
        return html.Div("Run analysis to see influence rankings.", className="alert-info")
    max_deg = max((r["degree"] for r in centrality), default=1)
    items   = []
    for i, row in enumerate(centrality):
        pct = (row["degree"] / max_deg) * 100 if max_deg else 0
        items.append(html.Li(className="influence-row", children=[
            html.Span(f"#{i+1}", className="influence-rank"),
            html.Span(f"r/{row['node']}", className="influence-name"),
            html.Div(className="influence-bar-wrap", children=[
                html.Div(className="influence-bar", style={"width": f"{pct:.0f}%"})
            ]),
            html.Span(f"{row['degree']}", className="influence-score"),
        ]))
    return html.Ul(items, className="influence-list")



# ──────────────────────────────────────────────────────────────────────────────
#  TAB SWITCHER  (Upload / File Path)
# ──────────────────────────────────────────────────────────────────────────────
@app.callback(
    Output("panel-upload",   "style"),
    Output("panel-filepath", "style"),
    Output("tab-upload",     "style"),
    Output("tab-filepath",   "style"),
    Input("tab-upload",      "n_clicks"),
    Input("tab-filepath",    "n_clicks"),
)
def switch_tab(up_clicks, fp_clicks):
    ctx  = callback_context
    trig = ctx.triggered[0]["prop_id"].split(".")[0] if ctx.triggered else "tab-upload"

    _active   = {"flex": "1", "textAlign": "center", "padding": "6px",
                 "borderRadius": "6px", "fontSize": "11px", "cursor": "pointer",
                 "background": "#131F38", "color": "#fff", "fontWeight": "600"}
    _inactive = {"flex": "1", "textAlign": "center", "padding": "6px",
                 "borderRadius": "6px", "fontSize": "11px", "cursor": "pointer",
                 "color": "#64748B"}

    if trig == "tab-filepath" and fp_clicks:
        return {"display": "none"}, {"display": "block"}, _inactive, _active
    return {"display": "block"}, {"display": "none"}, _active, _inactive


# ──────────────────────────────────────────────────────────────────────────────
#  ENTRYPOINT
# ──────────────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    print("Dash frontend -> http://127.0.0.1:8050/")
    print("Make sure backend.py is running: python backend.py")
    app.run(debug=True, port=8050)

