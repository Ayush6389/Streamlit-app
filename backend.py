"""
backend.py — FastAPI Analysis Server
Exposes all graph/community-detection logic as REST endpoints.
The Dash frontend (app.py) calls these endpoints instead of running
the heavy analysis in the browser process — eliminating the OOM crash.

Endpoints:
  POST /api/load-path      — load SNAP TSV from a server-side file path
  POST /api/load-demo      — load built-in demo graph
  POST /api/upload-tsv     — receive a streamed TSV file (chunked, no OOM)
  POST /api/analyze        — run chosen algorithm on loaded graph
  GET  /api/graph-elements — return Cytoscape elements (with max_nodes cap)
  GET  /api/centrality     — top-N centrality ranking
  GET  /api/stats          — graph statistics
  POST /api/simulate       — node-removal simulation
  GET  /api/nodes          — sorted node list for dropdowns
  GET  /health             — liveness probe
"""

import os, io, json, tempfile, logging
from typing import Optional

import pandas as pd
import networkx as nx
import uvicorn
from fastapi import FastAPI, HTTPException, UploadFile, File, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from utils.graph_engine import (
    load_snap_tsv, build_graph,
    detect_louvain, detect_label_propagation,
    detect_girvan_newman, detect_node2vec,
    compute_centrality, graph_stats,
    build_cytoscape_elements, simulate_removal,
    sentiment_stats,
)

# ── Logging ─────────────────────────────────────────────────────────────────
logging.basicConfig(level=logging.INFO, format="%(levelname)s │ %(message)s")
log = logging.getLogger("backend")

# ── App ──────────────────────────────────────────────────────────────────────
app = FastAPI(title="Reddit Graph Analysis API", version="2.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── In-memory session state (single-user dev server) ─────────────────────────
_state: dict = {
    "df":        None,   # pd.DataFrame  (edge list)
    "G":         None,   # nx.Graph
    "partition": None,   # {node: community_id}
    "stats":     None,   # graph_stats dict
    "centrality": None,  # list[dict]
    "source":    "none",
}

# ── Demo edge list (same as app.py) ──────────────────────────────────────────
_DEMO_EDGES = [
    ("technology","programming"),("technology","MachineLearning"),("programming","datascience"),
    ("MachineLearning","datascience"),("MachineLearning","artificial"),("datascience","Python"),
    ("Python","javascript"),("javascript","webdev"),("webdev","devops"),("devops","linux"),
    ("linux","cybersecurity"),("cybersecurity","netsec"),("netsec","hacking"),
    ("programming","compsci"),("compsci","algorithms"),("algorithms","Python"),
    ("science","physics"),("physics","chemistry"),("chemistry","biology"),
    ("biology","neuroscience"),("neuroscience","psychology"),("psychology","science"),
    ("physics","astronomy"),("astronomy","space"),("space","science"),
    ("geology","science"),("environment","science"),("mathematics","physics"),
    ("gaming","pcgaming"),("pcgaming","Steam"),("Steam","gaming"),
    ("gaming","NintendoSwitch"),("NintendoSwitch","gaming"),
    ("leagueoflegends","gaming"),("Minecraft","gaming"),("DotA2","pcgaming"),
    ("WorldOfWarcraft","gaming"),("gaming","PS5"),("PS5","Xbox"),
    ("investing","stocks"),("stocks","personalfinance"),("personalfinance","investing"),
    ("CryptoCurrency","Bitcoin"),("Bitcoin","investing"),("wallstreetbets","stocks"),
    ("Economics","investing"),("options","wallstreetbets"),("financialindependence","personalfinance"),
    ("movies","television"),("television","Netflix"),("Netflix","movies"),
    ("Music","movies"),("books","movies"),("anime","manga"),("manga","anime"),
    ("comicbooks","movies"),("podcasts","television"),("youtubers","television"),
    ("fitness","nutrition"),("nutrition","running"),("running","fitness"),
    ("yoga","meditation"),("meditation","fitness"),("DIY","fitness"),
    ("cooking","nutrition"),("travel","photography"),("photography","DIY"),
    ("fashion","lifestyle"),("lifestyle","fitness"),
    ("technology","science"),("science","psychology"),("gaming","technology"),
    ("finance","technology"),("media","technology"),("science","environment"),
    ("fitness","science"),("Music","psychology"),
]

def _make_demo_df() -> pd.DataFrame:
    rows = [{"SOURCE_SUBREDDIT": s, "TARGET_SUBREDDIT": t,
             "TIMESTAMP": "2016-01-01", "POST_LABEL": 1}
            for s, t in _DEMO_EDGES]
    rows += [{"SOURCE_SUBREDDIT": t, "TARGET_SUBREDDIT": s,
              "TIMESTAMP": "2016-01-01", "POST_LABEL": 1}
             for s, t in _DEMO_EDGES]
    return pd.DataFrame(rows)


def _run_algorithm(algo: str) -> dict:
    G = _state["G"]
    if algo == "louvain":
        return detect_louvain(G)
    elif algo == "label_propagation":
        return detect_label_propagation(G)
    elif algo == "girvan_newman":
        return detect_girvan_newman(G)
    elif algo == "node2vec":
        return detect_node2vec(G)
    else:
        raise ValueError(f"Unknown algorithm: {algo}")


# ────────────────────────────────────────────────────────────────────────────
#  REQUEST / RESPONSE MODELS
# ────────────────────────────────────────────────────────────────────────────

class LoadPathRequest(BaseModel):
    path: str
    max_edges: int = 5000

class AnalyzeRequest(BaseModel):
    algorithm: str = "louvain"   # louvain | label_propagation | girvan_newman | node2vec

class SimulateRequest(BaseModel):
    node: str

class GraphElementsRequest(BaseModel):
    max_nodes: int = 100


# ────────────────────────────────────────────────────────────────────────────
#  ENDPOINTS
# ────────────────────────────────────────────────────────────────────────────

@app.get("/health")
def health():
    return {"status": "ok", "graph_loaded": _state["G"] is not None}


@app.post("/api/load-demo")
def load_demo():
    df = _make_demo_df()
    G  = build_graph(df)
    _state.update(df=df, G=G, partition=None, stats=None, centrality=None,
                  source="demo")
    log.info("Demo graph loaded: %d nodes, %d edges", G.number_of_nodes(), G.number_of_edges())
    return {
        "status": "ok",
        "source": "demo",
        "nodes":  G.number_of_nodes(),
        "edges":  G.number_of_edges(),
        "message": f"Demo data loaded — {G.number_of_nodes()} subreddits, {G.number_of_edges()} edges",
    }


@app.post("/api/load-path")
def load_from_path(req: LoadPathRequest):
    """
    Load a SNAP TSV from a local server-side path.
    This completely avoids the browser OOM crash because the file
    never touches the browser — the server reads it directly.
    """
    path = req.path.strip().strip('"').strip("'")
    if not os.path.exists(path):
        raise HTTPException(404, f"File not found: {path}")
    if not path.lower().endswith(".tsv"):
        raise HTTPException(400, "File must be a .tsv file")

    file_size_mb = os.path.getsize(path) / (1024 * 1024)
    log.info("Loading %s (%.1f MB, max_edges=%d)", path, file_size_mb, req.max_edges)

    try:
        df = load_snap_tsv(path, max_edges=req.max_edges)
    except Exception as e:
        raise HTTPException(500, f"Failed to read file: {e}")

    G  = build_graph(df)
    s  = sentiment_stats(df)
    _state.update(df=df, G=G, partition=None, stats=None, centrality=None,
                  source=os.path.basename(path))

    return {
        "status":      "ok",
        "source":      os.path.basename(path),
        "file_size_mb": round(file_size_mb, 1),
        "rows_read":   len(df),
        "nodes":       G.number_of_nodes(),
        "edges":       G.number_of_edges(),
        "pct_negative": s.get("pct_neg", 0),
        "message": (
            f"Loaded {os.path.basename(path)} — "
            f"{G.number_of_nodes()} nodes, {G.number_of_edges()} edges "
            f"(first {req.max_edges:,} rows read)"
        ),
    }


@app.post("/api/upload-tsv")
async def upload_tsv(file: UploadFile = File(...), max_edges: int = 5000):
    """
    Chunked server-side TSV upload.
    The browser sends the raw file bytes directly to the server (no base64),
    so even large files won't cause an OOM crash.
    """
    if not file.filename.endswith(".tsv"):
        raise HTTPException(400, "Only .tsv files are accepted")

    # Write to a temp file so we can seek/read without loading all into RAM
    with tempfile.NamedTemporaryFile(suffix=".tsv", delete=False) as tmp:
        total_bytes = 0
        chunk_size  = 1024 * 1024  # 1 MB chunks
        while True:
            chunk = await file.read(chunk_size)
            if not chunk:
                break
            tmp.write(chunk)
            total_bytes += len(chunk)
        tmp_path = tmp.name

    log.info("Received %s → %.1f MB (temp: %s)", file.filename, total_bytes / 1e6, tmp_path)

    try:
        df = load_snap_tsv(tmp_path, max_edges=max_edges)
        G  = build_graph(df)
        s  = sentiment_stats(df)
        _state.update(df=df, G=G, partition=None, stats=None, centrality=None,
                      source=file.filename)
    except Exception as e:
        os.unlink(tmp_path)
        raise HTTPException(500, f"Failed to parse TSV: {e}")
    finally:
        try:
            os.unlink(tmp_path)
        except Exception:
            pass

    return {
        "status":       "ok",
        "source":       file.filename,
        "size_mb":      round(total_bytes / 1e6, 1),
        "rows_read":    len(df),
        "nodes":        G.number_of_nodes(),
        "edges":        G.number_of_edges(),
        "pct_negative": s.get("pct_neg", 0),
        "message": (
            f"Uploaded {file.filename} — "
            f"{G.number_of_nodes()} nodes, {G.number_of_edges()} edges"
        ),
    }


@app.post("/api/analyze")
def analyze(req: AnalyzeRequest):
    if _state["G"] is None:
        raise HTTPException(400, "No graph loaded. Call /api/load-demo or /api/load-path first.")

    G = _state["G"]
    log.info("Running algorithm: %s on %d nodes", req.algorithm, G.number_of_nodes())

    try:
        partition  = _run_algorithm(req.algorithm)
    except Exception as e:
        raise HTTPException(500, f"Algorithm failed: {e}")

    stats      = graph_stats(G, partition)
    centrality = compute_centrality(G, top_n=10)

    _state.update(partition=partition, stats=stats, centrality=centrality)

    return {
        "status":         "ok",
        "algorithm":      req.algorithm,
        "nodes":          stats["nodes"],
        "edges":          stats["edges"],
        "communities":    stats["communities"],
        "largest_size":   stats["largest_size"],
        "density":        stats["density"],
        "avg_clustering": stats["avg_clustering"],
        "community_sizes": stats["community_sizes"],
        "centrality":     centrality,
    }


@app.get("/api/graph-elements")
def graph_elements(max_nodes: int = 100):
    if _state["G"] is None:
        raise HTTPException(400, "No graph loaded")
    if _state["partition"] is None:
        raise HTTPException(400, "Run /api/analyze first")

    elements = build_cytoscape_elements(
        _state["G"], _state["partition"], max_nodes=max_nodes
    )
    return {"status": "ok", "elements": elements, "count": len(elements)}


@app.get("/api/nodes")
def list_nodes():
    if _state["G"] is None:
        raise HTTPException(400, "No graph loaded")
    nodes = sorted(_state["G"].nodes())
    return {"status": "ok", "nodes": nodes, "count": len(nodes)}


@app.get("/api/stats")
def get_stats():
    if _state["stats"] is None:
        raise HTTPException(400, "Run /api/analyze first")
    s = _state["stats"]
    return {
        "status":          "ok",
        "nodes":           s["nodes"],
        "edges":           s["edges"],
        "communities":     s["communities"],
        "largest_size":    s["largest_size"],
        "density":         s["density"],
        "avg_clustering":  s["avg_clustering"],
        "community_sizes": s["community_sizes"],
        "source":          _state["source"],
    }


@app.post("/api/simulate")
def simulate(req: SimulateRequest):
    if _state["G"] is None:
        raise HTTPException(400, "No graph loaded")
    if _state["partition"] is None:
        raise HTTPException(400, "Run /api/analyze first")

    result = simulate_removal(_state["G"], _state["partition"], req.node)
    if "error" in result:
        raise HTTPException(404, result["error"])
    return {"status": "ok", **result}


# ────────────────────────────────────────────────────────────────────────────
#  ENTRYPOINT  (with optional ngrok tunnel)
# ────────────────────────────────────────────────────────────────────────────

def start(port: int = 8000, ngrok_token: Optional[str] = None,
          ngrok_enabled: bool = False):
    """Start the API server, optionally opening an ngrok tunnel."""
    if ngrok_enabled:
        try:
            from pyngrok import ngrok, conf
            if ngrok_token:
                conf.get_default().auth_token = ngrok_token
            tunnel = ngrok.connect(port, bind_tls=True)
            public_url = tunnel.public_url
            log.info("ngrok tunnel active: %s", public_url)
            log.info("Share this URL with collaborators: %s/docs", public_url)
        except Exception as e:
            log.warning("ngrok failed (continuing without tunnel): %s", e)
            public_url = f"http://localhost:{port}"
    else:
        public_url = f"http://localhost:{port}"

    log.info("API server starting on http://localhost:%d", port)
    log.info("Swagger docs: http://localhost:%d/docs", port)
    uvicorn.run(app, host="0.0.0.0", port=port, log_level="warning")


if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser(description="Reddit Graph Analysis API Server")
    p.add_argument("--port",    type=int,  default=8000)
    p.add_argument("--ngrok",   action="store_true", help="Open ngrok tunnel")
    p.add_argument("--token",   type=str,  default="", help="ngrok authtoken")
    args = p.parse_args()
    start(port=args.port, ngrok_token=args.token or None, ngrok_enabled=args.ngrok)
