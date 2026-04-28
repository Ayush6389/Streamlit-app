"""
utils/graph_engine.py
Community detection engine — SNAP Reddit Hyperlinks dataset + algorithms.

TSV columns: SOURCE_SUBREDDIT  TARGET_SUBREDDIT  POST_ID  TIMESTAMP
             POST_LABEL  POST_PROPERTIES
"""

import io, random, base64
import numpy as np
import pandas as pd
import networkx as nx
from community import community_louvain
from networkx.algorithms.community import label_propagation_communities, girvan_newman
from sklearn.cluster import KMeans

# ──────────────────────────────────────────────────────────
#  COLOUR PALETTE  (10 distinct community colours)
# ──────────────────────────────────────────────────────────
PALETTE = [
    "#6366F1", "#EC4899", "#14B8A6", "#F59E0B", "#10B981",
    "#EF4444", "#8B5CF6", "#06B6D4", "#F97316", "#84CC16",
]


# ──────────────────────────────────────────────────────────
#  DATASET LOADER  — SNAP TSV (body or title file)
# ──────────────────────────────────────────────────────────

def load_snap_tsv(path: str, max_edges: int = 5000) -> pd.DataFrame:
    """
    Load the SNAP Reddit Hyperlinks TSV.
    Columns needed: SOURCE_SUBREDDIT, TARGET_SUBREDDIT.
    Keeps only the first `max_edges` rows for performance.
    """
    df = pd.read_csv(
        path, sep="\t",
        usecols=["SOURCE_SUBREDDIT", "TARGET_SUBREDDIT",
                 "TIMESTAMP", "POST_LABEL"],
        nrows=max_edges,
    )
    df["SOURCE_SUBREDDIT"] = df["SOURCE_SUBREDDIT"].str.strip().str.lower()
    df["TARGET_SUBREDDIT"] = df["TARGET_SUBREDDIT"].str.strip().str.lower()
    # drop self-loops
    df = df[df["SOURCE_SUBREDDIT"] != df["TARGET_SUBREDDIT"]]
    return df


def parse_uploaded_tsv(contents: str, max_edges: int = 5000) -> pd.DataFrame:
    """Decode a base64-encoded upload (dcc.Upload) and return the DataFrame."""
    _type, content_string = contents.split(",")
    decoded = base64.b64decode(content_string)
    df = pd.read_csv(
        io.BytesIO(decoded), sep="\t",
        usecols=["SOURCE_SUBREDDIT", "TARGET_SUBREDDIT",
                 "TIMESTAMP", "POST_LABEL"],
        nrows=max_edges,
    )
    df["SOURCE_SUBREDDIT"] = df["SOURCE_SUBREDDIT"].str.strip().str.lower()
    df["TARGET_SUBREDDIT"] = df["TARGET_SUBREDDIT"].str.strip().str.lower()
    df = df[df["SOURCE_SUBREDDIT"] != df["TARGET_SUBREDDIT"]]
    return df


# ──────────────────────────────────────────────────────────
#  GRAPH BUILDER
# ──────────────────────────────────────────────────────────

def build_graph(df: pd.DataFrame) -> nx.Graph:
    """
    Build an undirected weighted graph.
    Edge weight = number of hyperlinks between the two subreddits.
    """
    G = nx.Graph()
    grouped = (
        df.groupby(["SOURCE_SUBREDDIT", "TARGET_SUBREDDIT"])
        .size()
        .reset_index(name="weight")
    )
    for _, row in grouped.iterrows():
        G.add_edge(row["SOURCE_SUBREDDIT"], row["TARGET_SUBREDDIT"],
                   weight=int(row["weight"]))

    # Keep only the largest connected component for cleaner visuals
    if G.number_of_nodes() > 0:
        lcc = max(nx.connected_components(G), key=len)
        G = G.subgraph(lcc).copy()
    return G


# ──────────────────────────────────────────────────────────
#  SENTIMENT STATS (from POST_LABEL column)
# ──────────────────────────────────────────────────────────

def sentiment_stats(df: pd.DataFrame) -> dict:
    if "POST_LABEL" not in df.columns:
        return {}
    counts = df["POST_LABEL"].value_counts().to_dict()
    total = len(df)
    pos  = counts.get(1,  0)
    neg  = counts.get(-1, 0)
    return {
        "total":    total,
        "positive": pos,
        "negative": neg,
        "pct_neg":  round(100 * neg / total, 1) if total else 0,
    }


# ──────────────────────────────────────────────────────────
#  COMMUNITY DETECTION — 4 ALGORITHMS
# ──────────────────────────────────────────────────────────

def detect_louvain(G: nx.Graph) -> dict:
    return community_louvain.best_partition(G, random_state=42)


def detect_label_propagation(G: nx.Graph) -> dict:
    communities = list(label_propagation_communities(G))
    return {node: i for i, com in enumerate(communities) for node in com}


def detect_girvan_newman(G: nx.Graph, k: int = 6) -> dict:
    """Advance the GN iterator until we have ≥k communities."""
    # GN is slow on large graphs — use a small subgraph
    if G.number_of_nodes() > 150:
        top_nodes = sorted(G.nodes(), key=lambda n: G.degree(n), reverse=True)[:150]
        G = G.subgraph(top_nodes).copy()

    comp   = girvan_newman(G)
    result = None
    for communities in comp:
        result = communities
        if len(communities) >= k:
            break
    if result is None:
        return {node: 0 for node in G.nodes()}
    return {node: i for i, com in enumerate(result) for node in com}


def detect_node2vec(G: nx.Graph, n_clusters: int = 8) -> dict:
    """
    Approximate Node2Vec via 2nd-order adjacency features + KMeans.
    Uses only scipy-sparse-friendly numpy ops — no extra packages needed.
    """
    nodes = list(G.nodes())
    n     = len(nodes)
    idx   = {node: i for i, node in enumerate(nodes)}

    # Adjacency matrix (float32 for memory efficiency)
    adj = np.zeros((n, n), dtype=np.float32)
    for u, v, data in G.edges(data=True):
        w = data.get("weight", 1)
        adj[idx[u]][idx[v]] = w
        adj[idx[v]][idx[u]] = w

    # Row-normalise
    row_sums = adj.sum(axis=1, keepdims=True)
    row_sums[row_sums == 0] = 1
    P = adj / row_sums  # transition matrix

    # 1-hop + 2-hop walk features
    P2   = P @ P
    feat = np.hstack([P, P2])

    k      = min(n_clusters, n)
    labels = KMeans(n_clusters=k, n_init=10, random_state=42).fit_predict(feat)
    return dict(zip(nodes, labels.tolist()))


# ──────────────────────────────────────────────────────────
#  GRAPH STATISTICS
# ──────────────────────────────────────────────────────────

def graph_stats(G: nx.Graph, partition: dict) -> dict:
    n_communities = len(set(partition.values()))

    # community → members
    community_map: dict[int, list] = {}
    for node, comm in partition.items():
        community_map.setdefault(comm, []).append(node)

    sorted_comms = sorted(community_map.items(), key=lambda x: len(x[1]), reverse=True)
    largest_id   = sorted_comms[0][0] if sorted_comms else 0
    largest_size = len(sorted_comms[0][1]) if sorted_comms else 0

    try:
        density         = nx.density(G)
        avg_clustering  = nx.average_clustering(G)
    except Exception:
        density, avg_clustering = 0.0, 0.0

    return {
        "nodes":           G.number_of_nodes(),
        "edges":           G.number_of_edges(),
        "communities":     n_communities,
        "largest_id":      largest_id,
        "largest_size":    largest_size,
        "largest_name":    community_map.get(largest_id, []),
        "density":         round(density, 4),
        "avg_clustering":  round(avg_clustering, 4),
        "community_map":   community_map,
        "community_sizes": {k: len(v) for k, v in sorted_comms},
    }


# ──────────────────────────────────────────────────────────
#  CENTRALITY
# ──────────────────────────────────────────────────────────

def compute_centrality(G: nx.Graph, top_n: int = 10) -> list[dict]:
    degree      = nx.degree_centrality(G)
    betweenness = nx.betweenness_centrality(G, normalized=True)
    closeness   = nx.closeness_centrality(G)

    rows = [
        {
            "node":        node,
            "degree":      round(degree.get(node, 0), 4),
            "betweenness": round(betweenness.get(node, 0), 4),
            "closeness":   round(closeness.get(node, 0), 4),
        }
        for node in G.nodes()
    ]
    rows.sort(key=lambda r: r["degree"], reverse=True)
    return rows[:top_n]


# ──────────────────────────────────────────────────────────
#  CYTOSCAPE ELEMENT BUILDER
# ──────────────────────────────────────────────────────────

def build_cytoscape_elements(G: nx.Graph, partition: dict,
                              max_nodes: int = 100) -> list[dict]:
    """Return Cytoscape.js-compatible element list."""
    if G.number_of_nodes() > max_nodes:
        top_nodes = sorted(G.nodes(), key=lambda n: G.degree(n), reverse=True)[:max_nodes]
        G = G.subgraph(top_nodes).copy()

    deg     = dict(G.degree())
    max_deg = max(deg.values(), default=1)

    elements = []
    for node in G.nodes():
        comm  = partition.get(node, 0)
        color = PALETTE[comm % len(PALETTE)]
        size  = 18 + 28 * (deg[node] / max_deg)
        elements.append({
            "data": {
                "id":        node,
                "label":     node,
                "community": comm,
                "degree":    deg[node],
                "color":     color,
                "size":      round(size, 1),
            }
        })

    for u, v, data in G.edges(data=True):
        elements.append({
            "data": {
                "source": u,
                "target": v,
                "weight": data.get("weight", 1),
            }
        })

    return elements


# ──────────────────────────────────────────────────────────
#  SIMULATION — node removal impact
# ──────────────────────────────────────────────────────────

def simulate_removal(G: nx.Graph, partition: dict,
                     node_to_remove: str) -> dict:
    if node_to_remove not in G:
        return {"error": f"Node '{node_to_remove}' not found."}

    neighbours = list(G.neighbors(node_to_remove))
    G2 = G.copy()
    G2.remove_node(node_to_remove)

    # Re-detect with Louvain (fast)
    try:
        if G2.number_of_nodes() > 1:
            lcc2         = max(nx.connected_components(G2), key=len)
            G2_lcc       = G2.subgraph(lcc2).copy()
            new_partition = community_louvain.best_partition(G2_lcc, random_state=42)
        else:
            new_partition = {}
    except Exception:
        new_partition = {}

    old = graph_stats(G,  partition)
    new = graph_stats(G2, new_partition)

    return {
        "removed_node":     node_to_remove,
        "neighbours":       neighbours,
        "neighbour_count":  len(neighbours),
        "old_nodes":        old["nodes"],
        "new_nodes":        new["nodes"],
        "old_edges":        old["edges"],
        "new_edges":        new["edges"],
        "old_communities":  old["communities"],
        "new_communities":  new["communities"],
        "old_largest":      old["largest_size"],
        "new_largest":      new["largest_size"],
    }
