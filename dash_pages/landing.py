"""
pages/landing.py — Hero + Features + Use-Cases landing page layout.
"""
from dash import html, dcc


def layout():
    return html.Div([

        # ── HERO ──────────────────────────────────────────────
        html.Div(className="hero", children=[
            html.Div(className="hero-bg"),

            html.Div(className="hero-badge", children=[
                html.Span("🔬"), "Graph AI  ·  Social Network Analysis"
            ]),

            html.H1(children=[
                "Reddit Community ", html.Span("Intelligence", className="grad"), html.Br(),
                "System"
            ]),

            html.P(
                "Analyze, visualize, and understand social networks using graph algorithms "
                "and machine learning. Detect hidden communities in Reddit data — live or offline.",
                className="hero-sub"
            ),

            html.Div(className="hero-btns", children=[
                dcc.Link(
                    html.Button("Launch Dashboard", className="btn-primary"),
                    href="/dashboard",
                ),
                html.A("Learn More", href="#features", className="btn-outline",
                       style={"textDecoration": "none", "display": "inline-flex",
                              "alignItems": "center", "justifyContent": "center"}),
            ]),
        ]),

        # ── STATS ROW ──────────────────────────────────────────
        html.Div(className="stats-row", children=[
            html.Div(className="stat-item", children=[
                html.Div(children=["57", html.Span("+")], className="stat-value"),
                html.Div("Subreddit nodes", className="stat-label"),
            ]),
            html.Div(className="stat-item", children=[
                html.Div(children=["4"], className="stat-value"),
                html.Div("Detection algorithms", className="stat-label"),
            ]),
            html.Div(className="stat-item", children=[
                html.Div(children=["Real", html.Span("-time")], className="stat-value"),
                html.Div("Reddit API support", className="stat-label"),
            ]),
            html.Div(className="stat-item", children=[
                html.Div(children=["6"], className="stat-value"),
                html.Div("Community clusters", className="stat-label"),
            ]),
        ]),

        # ── FEATURES ──────────────────────────────────────────
        html.Div(className="section", children=[
            html.Div(className="section-label", children="Platform Capabilities"),
            html.Div(className="section-title", children=[
                "Everything you need for ", html.Br(),
                "Social Network Analysis"
            ]),
            html.P(
                "From raw graph data to rich community insights — powered by state-of-the-art algorithms.",
                className="section-sub"
            ),

            html.Div(className="feature-grid", children=[
                _feature("🔍", "Community Detection",
                         "Run Louvain, Label Propagation, Girvan-Newman, or Node2Vec+KMeans on live or static graph data."),
                _feature("🌐", "Interactive Network Graph",
                         "Explore node-link diagrams via Cytoscape.js. Nodes colored by community. Hover for details."),
                _feature("⭐", "Influence Analysis",
                         "Rank nodes by degree, betweenness, and closeness centrality. Find key connectors instantly."),
                _feature("🔮", "What-If Simulation",
                         "Remove any node and instantly see how the graph and community structure change."),
                _feature("📊", "Analytics Charts",
                         "Top-10 community bar charts, community size distributions — all with dark-mode Plotly."),
                _feature("🔑", "Live Reddit API",
                         "Connect your Reddit credentials and pull real subreddit hyperlink data on demand."),
            ]),
        ]),

        # ── USE CASES ─────────────────────────────────────────
        html.Div(className="section", style={"paddingTop": "0"}, children=[
            html.Div(className="section-label", children="Use Cases"),
            html.Div(className="section-title", children="Built for every team"),

            html.Div(className="use-case-grid", children=[
                _use_case("Research", "tag-research",
                          "Academic Research",
                          "Study community formation, information diffusion, and polarization in online social networks."),
                _use_case("Social", "tag-social",
                          "Social Media Analysis",
                          "Track cross-platform communities, detect echo chambers, and map subreddit relationships."),
                _use_case("Marketing", "tag-marketing",
                          "Marketing Insights",
                          "Identify influential communities for targeted campaigns and measure brand reach across Reddit."),
            ]),
        ]),

        # ── INSIGHTS / KEY FINDINGS ───────────────────────────
        html.Div(style={"background": "rgba(99,102,241,0.04)", "borderTop": "1px solid rgba(99,102,241,0.12)",
                        "borderBottom": "1px solid rgba(99,102,241,0.12)"}, children=[
            html.Div(className="section", children=[
                html.Div(className="section-label", children="Key Findings"),
                html.Div(className="section-title", children="What the data reveals"),

                html.Div(style={"display": "grid", "gridTemplateColumns": "repeat(auto-fill,minmax(300px,1fr))",
                                "gap": "20px", "marginTop": "36px"}, children=[
                    _finding("🔗", "Tight Tech Clusters",
                             "Programming, ML, and DataScience form a near-complete clique — 65%+ internal link density."),
                    _finding("🌉", "Bridge Nodes",
                             "r/technology and r/science act as bridges between tech and science clusters with high betweenness."),
                    _finding("📉", "Cascade Effect",
                             "Removing a single high-centrality node can fragment a community by up to 30%."),
                    _finding("🧠", "ML Precision",
                             "Node2Vec + KMeans achieves cluster purity comparable to Louvain with richer embeddings."),
                ]),
            ]),
        ]),

        # ── FOOTER ────────────────────────────────────────────
        html.Div(className="footer", children=[
            html.P([
                "Community Detection in Social Networks — Graph Algorithms & Machine Learning  ·  ",
                dcc.Link("Launch Dashboard", href="/dashboard",
                         style={"color": "#6366F1", "textDecoration": "none"}),
            ]),
            html.P("Built with Dash · NetworkX · Cytoscape.js · Plotly",
                   style={"marginTop": "6px", "fontSize": "12px"}),
        ]),
    ])


# ── helpers ──────────────────────────────────────────────────────────────────

def _feature(icon, title, desc):
    return html.Div(className="feature-card", children=[
        html.Div(icon, className="feature-icon"),
        html.Div(title, className="feature-title"),
        html.Div(desc, className="feature-desc"),
    ])


def _use_case(tag_label, tag_cls, title, desc):
    return html.Div(className="use-case-card", children=[
        html.Span(tag_label, className=f"use-case-tag {tag_cls}"),
        html.Div(title, className="use-case-title"),
        html.Div(desc, className="use-case-desc"),
    ])


def _finding(icon, title, desc):
    return html.Div(style={"background": "rgba(14,22,40,0.6)", "borderRadius": "14px",
                            "padding": "22px", "border": "1px solid rgba(99,102,241,0.15)"}, children=[
        html.Div(icon, style={"fontSize": "24px", "marginBottom": "10px"}),
        html.Div(title, style={"fontSize": "15px", "fontWeight": "600", "color": "#fff", "marginBottom": "6px"}),
        html.Div(desc,  style={"fontSize": "13px", "color": "#94A3B8", "lineHeight": "1.7"}),
    ])
