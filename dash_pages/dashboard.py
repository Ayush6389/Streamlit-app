"""
pages/dashboard.py — Full analytics dashboard layout.
All callbacks live in app.py.
"""
import dash_cytoscape as cyto
from dash import dcc, html

cyto.load_extra_layouts()

# ── Cytoscape stylesheet ──────────────────────────────────────────────────────
CYTO_STYLESHEET = [
    {
        "selector": "node",
        "style": {
            "background-color":    "data(color)",
            "width":               "data(size)",
            "height":              "data(size)",
            "label":               "data(label)",
            "color":               "#fff",
            "font-size":           "9px",
            "font-family":         "Inter, sans-serif",
            "text-valign":         "center",
            "text-halign":         "center",
            "text-outline-color":  "rgba(0,0,0,0.7)",
            "text-outline-width":  "1.5px",
            "border-width":        "1.5px",
            "border-color":        "rgba(255,255,255,0.15)",
            "transition-property": "background-color, width, height",
            "transition-duration": "0.2s",
        },
    },
    {
        "selector": "node:selected",
        "style": {"border-color": "#fff", "border-width": "3px"},
    },
    {
        "selector": "edge",
        "style": {
            "width":        1.2,
            "line-color":   "rgba(255,255,255,0.07)",
            "curve-style":  "bezier",
            "opacity":      0.8,
        },
    },
    {
        "selector": "edge:selected",
        "style": {"line-color": "#6366F1", "width": 2.5},
    },
]

ALGO_OPTIONS = [
    {"label": "Louvain",           "value": "louvain"},
    {"label": "Label Propagation", "value": "label_propagation"},
    {"label": "Girvan-Newman",     "value": "girvan_newman"},
    {"label": "Node2Vec + KMeans", "value": "node2vec"},
]

_INPUT_STYLE = {
    "width": "100%", "background": "#0E1628",
    "border": "1px solid rgba(255,255,255,0.08)",
    "borderRadius": "7px", "color": "#E2E8F0",
    "padding": "7px 10px", "fontSize": "12px",
    "marginBottom": "8px",
}

_BTN = lambda bg, border, color: {
    "width": "100%", "padding": "9px", "borderRadius": "8px",
    "background": bg, "border": f"1px solid {border}",
    "color": color, "fontSize": "12px", "fontWeight": "600",
    "cursor": "pointer",
}


def layout():
    return html.Div(className="dash-layout", children=[

        # ── SIDEBAR ──────────────────────────────────────────────────────────
        html.Div(className="sidebar", children=[

            # API status
            html.Div(style={"marginBottom": "16px", "display": "flex",
                            "alignItems": "center", "gap": "8px"}, children=[
                html.Div("BACKEND", className="sidebar-title",
                         style={"margin": "0"}),
                html.Div("Checking…", id="api-status-badge",
                         style={"fontSize": "11px", "color": "#64748B"}),
                dcc.Interval(id="api-health-interval",
                             interval=5000, n_intervals=0),
            ]),

            # ── DATA SOURCE TABS ─────────────────────────────────────────────
            html.Div(className="sidebar-section", children=[
                html.Div("DATA SOURCE", className="sidebar-title"),

                # Tab switcher
                html.Div(style={"display": "flex", "gap": "4px",
                                "background": "#0E1628", "borderRadius": "8px",
                                "padding": "3px", "marginBottom": "12px"}, children=[
                    html.Div("Upload File",   id="tab-upload",    n_clicks=0,
                             style={"flex": "1", "textAlign": "center",
                                    "padding": "6px", "borderRadius": "6px",
                                    "fontSize": "11px", "cursor": "pointer",
                                    "background": "#131F38", "color": "#fff",
                                    "fontWeight": "600"}),
                    html.Div("File Path",     id="tab-filepath",  n_clicks=0,
                             style={"flex": "1", "textAlign": "center",
                                    "padding": "6px", "borderRadius": "6px",
                                    "fontSize": "11px", "cursor": "pointer",
                                    "color": "#64748B"}),
                ]),

                # Panel: drag-drop upload (small files only)
                html.Div(id="panel-upload", children=[
                    dcc.Upload(
                        id="snap-upload",
                        children=html.Div([
                            html.Div("📂", style={"fontSize": "22px", "marginBottom": "4px"}),
                            html.Div("Drop .tsv here", style={"fontSize": "12px"}),
                            html.Div("Max ~50 MB via browser",
                                     style={"fontSize": "10px", "color": "#EF4444",
                                            "marginTop": "3px"}),
                        ]),
                        className="upload-zone",
                        multiple=False,
                    ),
                    html.Div(style={"marginTop": "8px",
                                    "background": "rgba(239,68,68,0.08)",
                                    "border": "1px solid rgba(239,68,68,0.2)",
                                    "borderRadius": "8px", "padding": "8px",
                                    "fontSize": "11px", "color": "#FCA5A5",
                                    "lineHeight": "1.6"}, children=[
                        html.Strong("Large files (>50 MB) will crash the browser."),
                        html.Br(),
                        "Use the 'File Path' tab for the full SNAP dataset.",
                    ]),
                ]),

                # Panel: server-side file path (bypasses browser RAM)
                html.Div(id="panel-filepath", style={"display": "none"}, children=[
                    html.Div([
                        html.Div(style={"background": "rgba(16,185,129,0.08)",
                                        "border": "1px solid rgba(16,185,129,0.2)",
                                        "borderRadius": "8px", "padding": "8px",
                                        "fontSize": "11px", "color": "#6EE7B7",
                                        "lineHeight": "1.6", "marginBottom": "10px"}, children=[
                            html.Strong("No browser memory used."),
                            " The server reads the file directly — safe for 500MB+ files.",
                        ]),
                        html.Div("Full path to .tsv file", className="sidebar-label"),
                        dcc.Input(
                            id="file-path-input",
                            type="text",
                            placeholder="C:\\path\\to\\soc-redditHyperlinks-body.tsv",
                            debounce=False,
                            style={**_INPUT_STYLE, "marginBottom": "8px"},
                        ),
                        html.Div("Max edges to read", className="sidebar-label"),
                        dcc.Input(
                            id="max-edges-input", type="number",
                            value=5000, min=500, max=100000, step=500,
                            style={**_INPUT_STYLE, "marginBottom": "10px"},
                        ),
                        html.Button(
                            "Load from Path",
                            id="load-path-btn", n_clicks=0,
                            style=_BTN("rgba(20,184,166,0.15)",
                                       "rgba(20,184,166,0.35)", "#5EEAD4"),
                        ),
                    ]),
                ]),

                html.Div(style={"margin": "12px 0 10px",
                                "borderTop": "1px solid rgba(255,255,255,0.06)"}),

                html.Button(
                    "⚡ Use Built-in Demo Data",
                    id="load-demo-btn", n_clicks=0,
                    style=_BTN("rgba(99,102,241,0.15)",
                               "rgba(99,102,241,0.3)", "#A5B4FC"),
                ),
                html.Div(id="upload-status", style={"marginTop": "8px", "fontSize": "11px"}),

                # Hidden input/button required by app.py callbacks even when
                # panel-upload is shown (to avoid PreventUpdate issues)
                html.Div(style={"display": "none"}, children=[
                    dcc.Input(id="max-edges-input-hidden", type="number", value=5000),
                ]),
            ]),

            # ── ALGORITHM ───────────────────────────────────────────────────
            html.Div(style={"borderTop": "1px solid rgba(255,255,255,0.06)",
                            "paddingTop": "16px", "marginBottom": "16px"}, children=[
                html.Div("ALGORITHM", className="sidebar-title"),
                dcc.RadioItems(
                    id="algo-select",
                    options=ALGO_OPTIONS,
                    value="louvain",
                    labelStyle={"display": "block", "marginBottom": "10px",
                                "fontSize": "13px", "color": "#94A3B8",
                                "cursor": "pointer"},
                    inputStyle={"marginRight": "8px", "accentColor": "#6366F1"},
                ),
            ]),

            # ── GRAPH CONTROLS ───────────────────────────────────────────────
            html.Div(style={"borderTop": "1px solid rgba(255,255,255,0.06)",
                            "paddingTop": "16px"}, children=[
                html.Div("GRAPH CONTROLS", className="sidebar-title"),

                html.Div("Max nodes in view", className="sidebar-label"),
                dcc.Slider(id="max-nodes-slider", min=30, max=150, step=10, value=80,
                           marks={30: "30", 80: "80", 150: "150"},
                           tooltip={"placement": "bottom", "always_visible": False}),

                html.Div(style={"height": "12px"}),
                html.Div("Layout", className="sidebar-label"),
                dcc.Dropdown(
                    id="graph-layout-select",
                    options=[
                        {"label": "Cose (Force-directed)", "value": "cose"},
                        {"label": "Circle",                "value": "circle"},
                        {"label": "Grid",                  "value": "grid"},
                        {"label": "Breadthfirst",          "value": "breadthfirst"},
                        {"label": "Concentric",            "value": "concentric"},
                    ],
                    value="cose", clearable=False,
                    style={"fontSize": "12px"},
                ),
                html.Div(style={"height": "14px"}),

                html.Button(
                    "▶  Run Analysis",
                    id="run-analysis-btn", n_clicks=0,
                    style={
                        "width": "100%", "padding": "11px", "borderRadius": "9px",
                        "background": "linear-gradient(135deg,#6366F1,#4F46E5)",
                        "border": "none", "color": "#fff", "fontSize": "13px",
                        "fontWeight": "700", "cursor": "pointer",
                        "boxShadow": "0 4px 16px rgba(99,102,241,0.4)",
                    },
                ),
            ]),
        ]),  # end sidebar

        # ── MAIN CONTENT ──────────────────────────────────────────────────────
        html.Div(className="dash-main", children=[

            # Header
            html.Div(style={"display": "flex", "justifyContent": "space-between",
                            "alignItems": "center", "marginBottom": "24px"}, children=[
                html.Div(children=[
                    html.Div("Community Intelligence Dashboard",
                             style={"fontSize": "22px", "fontWeight": "700",
                                    "color": "#fff",
                                    "fontFamily": "Space Grotesk, sans-serif"}),
                    html.Div(id="data-source-label",
                             style={"fontSize": "13px", "color": "#64748B",
                                    "marginTop": "2px"}),
                ]),
                dcc.Loading(id="global-loader", type="dot", color="#6366F1",
                            children=html.Div(id="loader-target",
                                             style={"width": "1px", "height": "1px"})),
            ]),

            # ── KPI ROW ──
            html.Div(className="kpi-row", children=[
                _kpi("kpi-nodes",       "Total Nodes",     "—", "Subreddits"),
                _kpi("kpi-edges",       "Total Edges",     "—", "Hyperlinks"),
                _kpi("kpi-communities", "Communities",     "—", "Detected clusters"),
                _kpi("kpi-largest",     "Largest Cluster", "—", "nodes"),
                _kpi("kpi-density",     "Graph Density",   "—", "connectivity ratio"),
                _kpi("kpi-clustering",  "Avg Clustering",  "—", "transitivity"),
            ]),

            # ── NETWORK GRAPH ──
            html.Div(className="panel", children=[
                html.Div(style={"display": "flex", "justifyContent": "space-between",
                                "alignItems": "flex-start"}, children=[
                    html.Div([
                        html.Div("🌐  Network Graph", className="panel-title"),
                        html.Div("Nodes = subreddits · Colors = communities · "
                                 "Size = degree · Click node for details",
                                 className="panel-sub"),
                    ]),
                    html.Div(id="selected-node-info",
                             style={"fontSize": "12px", "color": "#94A3B8",
                                    "textAlign": "right", "maxWidth": "260px"}),
                ]),
                cyto.Cytoscape(
                    id="network-graph",
                    elements=[],
                    layout={"name": "cose", "animate": True,
                            "animationDuration": 600, "nodeRepulsion": 6000,
                            "idealEdgeLength": 80, "gravity": 1.2},
                    style={"height": "480px", "background": "#0E1628",
                           "borderRadius": "12px"},
                    stylesheet=CYTO_STYLESHEET,
                    responsive=True,
                    minZoom=0.2, maxZoom=3,
                ),
            ]),

            # ── CHARTS ROW ──
            html.Div(style={"display": "grid",
                            "gridTemplateColumns": "1fr 1fr",
                            "gap": "20px", "marginBottom": "20px"}, children=[
                html.Div(className="panel", style={"marginBottom": "0"}, children=[
                    html.Div("📊  Top 10 Communities by Size", className="panel-title"),
                    html.Div("Ranked by number of nodes",      className="panel-sub"),
                    dcc.Graph(id="community-bar-chart",
                              config={"displayModeBar": False},
                              style={"height": "320px"}),
                ]),
                html.Div(className="panel", style={"marginBottom": "0"}, children=[
                    html.Div("🥧  Community Size Distribution", className="panel-title"),
                    html.Div("Proportion of nodes per community", className="panel-sub"),
                    dcc.Graph(id="community-pie-chart",
                              config={"displayModeBar": False},
                              style={"height": "320px"}),
                ]),
            ]),

            # ── INFLUENCE + SIMULATION ROW ──
            html.Div(style={"display": "grid",
                            "gridTemplateColumns": "1fr 1fr",
                            "gap": "20px"}, children=[
                html.Div(className="panel", style={"marginBottom": "0"}, children=[
                    html.Div("⭐  Top Influential Nodes",          className="panel-title"),
                    html.Div("Ranked by degree centrality",        className="panel-sub"),
                    html.Div(id="influence-list"),
                ]),
                html.Div(className="panel", style={"marginBottom": "0"}, children=[
                    html.Div("🔮  What-If Simulation",             className="panel-title"),
                    html.Div("Remove a node and observe structural changes",
                             className="panel-sub"),
                    html.Div("Select node to remove", className="sidebar-label"),
                    dcc.Dropdown(
                        id="sim-node-select",
                        options=[], placeholder="Run analysis first…",
                        clearable=False,
                        style={"marginBottom": "12px", "fontSize": "13px"},
                    ),
                    html.Button(
                        "Simulate Removal",
                        id="sim-run-btn", n_clicks=0,
                        style={
                            "padding": "9px 22px", "borderRadius": "8px",
                            "background": "rgba(245,158,11,0.15)",
                            "border": "1px solid rgba(245,158,11,0.3)",
                            "color": "#FCD34D", "fontSize": "13px",
                            "fontWeight": "600", "cursor": "pointer",
                            "marginBottom": "16px",
                        },
                    ),
                    html.Div(id="sim-result"),
                ]),
            ]),
        ]),

        # ── STORES ───────────────────────────────────────────────────────────
        dcc.Store(id="load-status-store", data="idle"),
    ])


# ── helpers ──────────────────────────────────────────────────────────────────
def _kpi(elem_id, label, value, sub):
    return html.Div(className="kpi-card", children=[
        html.Div(label, className="kpi-label"),
        html.Div(value, id=elem_id, className="kpi-value"),
        html.Div(sub,   className="kpi-sub"),
    ])
