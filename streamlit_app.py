import os, io, tempfile, warnings
import pandas as pd, networkx as nx
import streamlit as st
import plotly.graph_objects as go
from pyvis.network import Network
import streamlit.components.v1 as components
from community import community_louvain
from utils.graph_engine import (
    load_snap_tsv, build_graph,
    detect_louvain, detect_label_propagation,
    detect_girvan_newman, detect_node2vec,
    compute_centrality, graph_stats, simulate_removal, PALETTE,
)
warnings.filterwarnings("ignore")

st.set_page_config(page_title="Reddit Graph AI", page_icon="🕸️", layout="wide",
                   initial_sidebar_state="expanded")

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;600;700&family=Space+Grotesk:wght@700&display=swap');
html,body,[class*="css"]{font-family:'Inter',sans-serif!important;}
.stApp{background:#06091A!important;}
section[data-testid="stSidebar"]{background:#0B1120!important;border-right:1px solid #7C3AED44!important;}
#MainMenu,footer,header{visibility:hidden;}
button[data-testid="baseButton-secondary"]{background:transparent!important;border:none!important;padding:0!important;}
/* Upload zone */
.upload-zone{background:linear-gradient(135deg,#0d1a3a,#120d2a);border:2px dashed #7C3AED88;
border-radius:20px;padding:48px 32px;text-align:center;margin-bottom:24px;}
.upload-zone h2{font-family:'Space Grotesk',sans-serif;font-size:28px;font-weight:700;
color:#fff;margin:12px 0 8px;}
.upload-zone p{color:#64748B;font-size:14px;max-width:500px;margin:0 auto;line-height:1.6;}
.upload-method{background:#0B1120;border:1px solid #ffffff12;border-radius:14px;
padding:20px;margin-top:16px;}
.upload-method h4{color:#A78BFA;font-size:13px;font-weight:700;text-transform:uppercase;
letter-spacing:.8px;margin:0 0 10px;}
.limit-badge{display:inline-block;background:#7C3AED22;border:1px solid #7C3AED66;
color:#C4B5FD;font-size:11px;font-weight:700;padding:3px 10px;border-radius:99px;
letter-spacing:.5px;margin-bottom:8px;}
.kpi-btn{border-radius:14px;padding:16px 14px;cursor:pointer;border:1.5px solid;
         transition:all .2s;width:100%;text-align:left;margin-bottom:4px;}
.kpi-btn:hover{transform:translateY(-2px);box-shadow:0 8px 24px rgba(0,0,0,.4);}
.kpi-btn.active{box-shadow:0 0 0 2px #fff4;}
.kv{font-family:'Space Grotesk',sans-serif;font-size:28px;font-weight:700;line-height:1.1;margin:4px 0;}
.kl{font-size:10px;font-weight:700;text-transform:uppercase;letter-spacing:1px;opacity:.7;}
.ks{font-size:11px;margin-top:3px;opacity:.6;}
.ir{display:flex;align-items:center;gap:8px;padding:8px 0;border-bottom:1px solid #ffffff0f;}
.irr{font-size:11px;font-weight:800;width:22px;color:#7C3AED;}
.irn{font-size:13px;font-weight:600;color:#fff;flex:1;}
.ibw{width:80px;height:5px;background:#ffffff14;border-radius:3px;overflow:hidden;}
.ib{height:5px;border-radius:3px;background:linear-gradient(90deg,#7C3AED,#EC4899);}
.isc{font-size:11px;color:#A78BFA;font-weight:700;width:36px;text-align:right;}
.sg{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-top:10px;}
.sc{background:#0F1929;border-radius:10px;padding:12px;text-align:center;border:1px solid #ffffff12;}
.scl{font-size:10px;color:#64748B;margin-bottom:4px;font-weight:600;}
.scv{font-size:22px;font-weight:700;color:#fff;font-family:'Space Grotesk',sans-serif;}
.neg .scv{color:#F87171;} .pos .scv{color:#34D399;}
.sh{font-family:'Space Grotesk',sans-serif;font-size:13px;font-weight:700;
    color:#A78BFA;text-transform:uppercase;letter-spacing:1px;margin:6px 0 10px;}
.empty-box{padding:50px;text-align:center;color:#374151;
           border:1px dashed;border-radius:14px;font-size:14px;}
</style>
""", unsafe_allow_html=True)

# ── session state defaults ────────────────────────────────────────────────────
DEFAULTS = dict(G=None, partition=None, stats=None, centrality=[],
                sim_result=None, sim_graph_html=None,
                graph_html=None, prev_max_nodes=80, kpi_focus=None)
for k, v in DEFAULTS.items():
    if k not in st.session_state: st.session_state[k] = v

# ── demo data ─────────────────────────────────────────────────────────────────
DEMO = [
    ("technology","programming"),("technology","MachineLearning"),("programming","datascience"),
    ("MachineLearning","datascience"),("MachineLearning","artificial"),("datascience","Python"),
    ("Python","javascript"),("javascript","webdev"),("webdev","devops"),("devops","linux"),
    ("linux","cybersecurity"),("cybersecurity","netsec"),("programming","compsci"),
    ("compsci","algorithms"),("algorithms","Python"),("science","physics"),
    ("physics","chemistry"),("chemistry","biology"),("biology","neuroscience"),
    ("neuroscience","psychology"),("psychology","science"),("physics","astronomy"),
    ("astronomy","space"),("space","science"),("mathematics","physics"),
    ("gaming","pcgaming"),("pcgaming","Steam"),("Steam","gaming"),("gaming","NintendoSwitch"),
    ("leagueoflegends","gaming"),("Minecraft","gaming"),("gaming","PS5"),("PS5","Xbox"),
    ("investing","stocks"),("stocks","personalfinance"),("personalfinance","investing"),
    ("CryptoCurrency","Bitcoin"),("Bitcoin","investing"),("wallstreetbets","stocks"),
    ("movies","television"),("television","Netflix"),("Netflix","movies"),
    ("Music","movies"),("books","movies"),("anime","manga"),
    ("fitness","nutrition"),("nutrition","running"),("running","fitness"),
    ("yoga","meditation"),("meditation","fitness"),("cooking","nutrition"),
    ("technology","science"),("gaming","technology"),("fitness","science"),
]

@st.cache_data
def make_demo():
    rows = [{"SOURCE_SUBREDDIT":s,"TARGET_SUBREDDIT":t,"POST_LABEL":1} for s,t in DEMO]
    rows += [{"SOURCE_SUBREDDIT":t,"TARGET_SUBREDDIT":s,"POST_LABEL":1} for s,t in DEMO]
    return pd.DataFrame(rows)

# ── helpers ───────────────────────────────────────────────────────────────────
CARD_STYLES = [
    ("#1E1040","#7C3AED","#C4B5FD"),("#1F0A2A","#EC4899","#F9A8D4"),
    ("#0A1F1E","#14B8A6","#5EEAD4"),("#1E1600","#F59E0B","#FCD34D"),
    ("#0F1340","#6366F1","#A5B4FC"),("#1F0A0A","#EF4444","#FCA5A5"),
]

def dark_fig():
    return dict(plot_bgcolor="#0B1120",paper_bgcolor="#0B1120",
                font=dict(color="#E2E8F0",family="Inter,sans-serif",size=12),
                margin=dict(l=6,r=6,t=6,b=6),
                xaxis=dict(gridcolor="rgba(255,255,255,0.06)",zeroline=False),
                yaxis=dict(gridcolor="rgba(255,255,255,0.06)",zeroline=False))

def pyvis_html(G, partition, max_nodes=80, focus_comm=None, highlight_nodes=None, removed=None):
    """Build PyVis HTML. focus_comm dims other communities. removed dims that node."""
    if G.number_of_nodes() > max_nodes:
        top = sorted(G.nodes(), key=lambda n: G.degree(n), reverse=True)[:max_nodes]
        G = G.subgraph(top).copy()
    net = Network(height="520px", width="100%", bgcolor="#0B1120", font_color="#fff")
    net.barnes_hut(gravity=-9000, central_gravity=0.25, spring_length=130, spring_strength=0.05)
    deg = dict(G.degree())
    mx  = max(deg.values(), default=1)
    for n in G.nodes():
        c   = partition.get(n, 0)
        col = PALETTE[c % len(PALETTE)]
        sz  = 14 + 26*(deg[n]/mx)
        opacity = 1.0
        border  = "#ffffff33"
        if focus_comm is not None and c != focus_comm:
            col = "#1a1a2e"; opacity = 0.25
        if highlight_nodes and n in highlight_nodes:
            border = "#fff"; sz = min(sz*1.4, 60)
        if removed and n == removed:
            col = "#FF000066"; border = "#FF0000"
        net.add_node(n, label=n, color=col, size=sz,
                     title=f"<b>r/{n}</b><br>Community {c} | Degree {deg[n]}",
                     borderWidth=2, borderWidthSelected=4)
    for u,v in G.edges():
        ec = "rgba(255,255,255,0.08)"
        if focus_comm is not None:
            uc, vc = partition.get(u,0), partition.get(v,0)
            if uc == focus_comm and vc == focus_comm: ec = PALETTE[focus_comm%len(PALETTE)]+"88"
        net.add_edge(u, v, color=ec, width=1)
    net.set_options('{"physics":{"stabilization":{"iterations":120}},'
                    '"edges":{"smooth":{"type":"continuous"}}}')
    try: return net.generate_html()
    except Exception:
        with tempfile.NamedTemporaryFile(suffix=".html",delete=False,mode="w") as f:
            net.save_graph(f.name); return open(f.name).read()

# ══════════════════════════════════════════════════════════════════════════════
#  SIDEBAR
# ══════════════════════════════════════════════════════════════════════════════
with st.sidebar:
    st.markdown("<div style='font-family:Space Grotesk,sans-serif;font-size:22px;"
                "font-weight:700;color:#fff;padding:8px 0'>Reddit<span style="
                "'color:#7C3AED'>Graph</span>AI</div>", unsafe_allow_html=True)
    st.caption("Community Detection · Graph ML")
    st.divider()

    st.markdown('<div class="sh">📂 Data Source</div>', unsafe_allow_html=True)
    src = st.radio("src", ["⚡ Demo","📁 Upload","📂 File Path"], label_visibility="collapsed")

    if src == "⚡ Demo":
        if st.button("Load Demo Data", use_container_width=True, type="primary"):
            with st.spinner("Building graph…"):
                df=make_demo(); G=build_graph(df)
                st.session_state.update(G=G,partition=None,stats=None,centrality=[],
                                        sim_result=None,sim_graph_html=None,
                                        graph_html=None,kpi_focus=None)
            st.success(f"✅ {G.number_of_nodes()} nodes · {G.number_of_edges()} edges")

    elif src == "📁 Upload":
        st.warning("Files >50 MB → use File Path", icon="⚠️")
        up = st.file_uploader("Drop .tsv", type=["tsv"], label_visibility="collapsed")
        me = st.number_input("Max rows", 500, 50000, 5000, 500, key="ume")
        if up and st.button("Load File", use_container_width=True):
            try:
                raw=up.read().decode("utf-8","ignore")
                df=pd.read_csv(io.StringIO(raw),sep="\t",
                               usecols=["SOURCE_SUBREDDIT","TARGET_SUBREDDIT","POST_LABEL"],
                               nrows=int(me))
                df["SOURCE_SUBREDDIT"]=df["SOURCE_SUBREDDIT"].str.strip().str.lower()
                df["TARGET_SUBREDDIT"]=df["TARGET_SUBREDDIT"].str.strip().str.lower()
                df=df[df["SOURCE_SUBREDDIT"]!=df["TARGET_SUBREDDIT"]]
                G=build_graph(df)
                st.session_state.update(G=G,partition=None,stats=None,centrality=[],
                                        sim_result=None,sim_graph_html=None,graph_html=None,kpi_focus=None)
                st.success(f"✅ {G.number_of_nodes()} nodes")
            except Exception as e: st.error(f"Error: {e}")
    else:
        st.info("No browser memory used — safe for 500MB+ files", icon="✅")
        fp=st.text_input("Full path to .tsv",placeholder=r"C:\...\soc-redditHyperlinks-body.tsv")
        me2=st.number_input("Max rows",500,100000,5000,500,key="pme")
        if st.button("Load from Path",use_container_width=True):
            fp=(fp or "").strip().strip('"')
            if not fp: st.error("Enter a path")
            elif not os.path.exists(fp): st.error("File not found")
            else:
                with st.spinner("Reading…"):
                    df=load_snap_tsv(fp,max_edges=int(me2)); G=build_graph(df)
                    st.session_state.update(G=G,partition=None,stats=None,centrality=[],
                                            sim_result=None,sim_graph_html=None,graph_html=None,kpi_focus=None)
                st.success(f"✅ {G.number_of_nodes()} nodes · {G.number_of_edges()} edges")

    st.divider()
    st.markdown('<div class="sh">🧠 Algorithm</div>', unsafe_allow_html=True)
    algo=st.radio("algo",["Louvain","Label Propagation","Girvan-Newman","Node2Vec + KMeans"],
                  label_visibility="collapsed")

    st.divider()
    st.markdown('<div class="sh">🎛️ Graph Controls</div>', unsafe_allow_html=True)
    max_nodes=st.slider("Max nodes in view",30,150,80,10)

    # FIX 1: invalidate cached graph HTML when slider changes
    if max_nodes != st.session_state.prev_max_nodes:
        st.session_state.graph_html = None
        st.session_state.prev_max_nodes = max_nodes

    if st.session_state.kpi_focus is not None:
        focus_label = f"Community {st.session_state.kpi_focus}"
        st.info(f"🔍 Filtering: {focus_label}", icon="🎯")
        if st.button("Clear filter"):
            st.session_state.kpi_focus = None
            st.session_state.graph_html = None

    st.divider()
    run=st.button("▶  Run Analysis", use_container_width=True, type="primary")

if run:
    G=st.session_state.get("G")
    if G is None: st.sidebar.error("Load data first!")
    else:
        fns={"Louvain":detect_louvain,"Label Propagation":detect_label_propagation,
             "Girvan-Newman":detect_girvan_newman,"Node2Vec + KMeans":detect_node2vec}
        with st.spinner(f"Running {algo}…"):
            try:
                p=fns[algo](G); s=graph_stats(G,p); c=compute_centrality(G,top_n=10)
                st.session_state.update(partition=p,stats=s,centrality=c,
                                        sim_result=None,sim_graph_html=None,
                                        graph_html=None,kpi_focus=None)
                st.success("✅ Analysis complete!")
            except Exception as e: st.error(f"Error: {e}")

# ══════════════════════════════════════════════════════════════════════════════
#  MAIN CONTENT
# ══════════════════════════════════════════════════════════════════════════════
G         = st.session_state.get("G")
partition = st.session_state.get("partition")
stats     = st.session_state.get("stats")
centrality= st.session_state.get("centrality",[])

st.markdown("<div style='font-family:Space Grotesk,sans-serif;font-size:26px;"
            "font-weight:700;color:#fff;margin-bottom:4px'>Community Intelligence Dashboard</div>"
            "<div style='color:#64748B;font-size:13px;margin-bottom:20px'>"
            "Reddit Social Network Analysis · Graph Algorithms · Machine Learning</div>",
            unsafe_allow_html=True)

# ── Prominent Upload Zone (shown when no data loaded) ─────────────────────────
if G is None:
    st.markdown("""
    <div class="upload-zone">
      <div style='font-size:52px'>🕸️</div>
      <h2>Load Your Reddit Dataset</h2>
      <p>Upload the SNAP Reddit Hyperlinks TSV file, paste a local file path,
         or use the built-in demo data to get started instantly.</p>
      <div class="limit-badge">⬆ Supports files up to 500 MB</div>
    </div>""", unsafe_allow_html=True)

    m1, m2, m3 = st.columns(3)

    with m1:
        st.markdown('<div class="upload-method"><h4>📁 Upload File</h4></div>',
                    unsafe_allow_html=True)
        up_main = st.file_uploader("Drop .tsv here (up to 500 MB)",
                                   type=["tsv"], key="up_main",
                                   label_visibility="collapsed")
        me_main = st.number_input("Max rows to read", 500, 500000, 10000, 1000,
                                  key="mme_main")
        if up_main:
            if st.button("⚡ Load Uploaded File", use_container_width=True,
                         type="primary", key="btn_up_main"):
                try:
                    raw = up_main.read().decode("utf-8", "ignore")
                    df  = pd.read_csv(io.StringIO(raw), sep="\t",
                                      usecols=["SOURCE_SUBREDDIT","TARGET_SUBREDDIT","POST_LABEL"],
                                      nrows=int(me_main))
                    df["SOURCE_SUBREDDIT"] = df["SOURCE_SUBREDDIT"].str.strip().str.lower()
                    df["TARGET_SUBREDDIT"] = df["TARGET_SUBREDDIT"].str.strip().str.lower()
                    df = df[df["SOURCE_SUBREDDIT"] != df["TARGET_SUBREDDIT"]]
                    Gx = build_graph(df)
                    st.session_state.update(G=Gx, partition=None, stats=None,
                                            centrality=[], sim_result=None,
                                            sim_graph_html=None, graph_html=None,
                                            kpi_focus=None)
                    st.success(f"✅ {Gx.number_of_nodes()} nodes · {Gx.number_of_edges()} edges")
                    st.rerun()
                except Exception as e:
                    st.error(f"Parse error: {e}")

    with m2:
        st.markdown('<div class="upload-method"><h4>📂 File Path (Large Files)</h4></div>',
                    unsafe_allow_html=True)
        st.caption("Server reads directly — zero browser memory")
        fp_main = st.text_input("Full path to .tsv",
                                placeholder=r"C:\Downloads\soc-redditHyperlinks-body.tsv",
                                key="fp_main")
        me_fp = st.number_input("Max rows", 500, 500000, 10000, 1000, key="mme_fp")
        if st.button("📂 Load from Path", use_container_width=True,
                     type="primary", key="btn_fp_main"):
            fp_main = (fp_main or "").strip().strip('"')
            if not fp_main: st.error("Enter a file path")
            elif not os.path.exists(fp_main): st.error(f"File not found:\n{fp_main}")
            else:
                with st.spinner("Reading file…"):
                    df  = load_snap_tsv(fp_main, max_edges=int(me_fp))
                    Gx  = build_graph(df)
                    st.session_state.update(G=Gx, partition=None, stats=None,
                                            centrality=[], sim_result=None,
                                            sim_graph_html=None, graph_html=None,
                                            kpi_focus=None)
                st.success(f"✅ {Gx.number_of_nodes()} nodes · {Gx.number_of_edges()} edges")
                st.rerun()

    with m3:
        st.markdown('<div class="upload-method"><h4>⚡ Demo Data</h4></div>',
                    unsafe_allow_html=True)
        st.caption("57 subreddits · 6 communities · Ready instantly")
        st.markdown("<br>", unsafe_allow_html=True)
        if st.button("⚡ Load Demo Data", use_container_width=True,
                     type="primary", key="btn_demo_main"):
            with st.spinner("Building graph…"):
                df = make_demo(); Gx = build_graph(df)
                st.session_state.update(G=Gx, partition=None, stats=None,
                                        centrality=[], sim_result=None,
                                        sim_graph_html=None, graph_html=None,
                                        kpi_focus=None)
            st.success(f"✅ {Gx.number_of_nodes()} nodes · {Gx.number_of_edges()} edges")
            st.rerun()

        st.markdown("<br>", unsafe_allow_html=True)
        st.info("📥 Download the full SNAP dataset from:\n"
                "snap.stanford.edu/data/soc-RedditHyperlinks.html", icon="🔗")

    st.stop()   # don't render rest of dashboard until data is loaded

# ── FIX 3: Clickable KPI Cards ────────────────────────────────────────────────
if stats:
    # Find nodes in each community for click-through
    comm_nodes = {}
    for node, c in partition.items():
        comm_nodes.setdefault(c, []).append(node)
    largest_comm = max(comm_nodes, key=lambda c: len(comm_nodes[c]))

kpi_items=[
    ("Total Nodes",  f"{stats['nodes']:,}"        if stats else "—", "Subreddits",        None,              0),
    ("Total Edges",  f"{stats['edges']:,}"         if stats else "—", "Hyperlinks",        None,              1),
    ("Communities",  str(stats["communities"])     if stats else "—", "Click to explore ↓", "communities",   2),
    ("Largest Clust",str(stats["largest_size"])    if stats else "—", "Click to highlight ↓","largest",      3),
    ("Graph Density",str(stats["density"])         if stats else "—", "Connectivity ratio", None,             4),
    ("Avg Clustering",str(stats["avg_clustering"]) if stats else "—", "Transitivity",      None,             5),
]
cols=st.columns(6)
for col,(label,val,sub,action,idx) in zip(cols,kpi_items):
    bg,border,color=CARD_STYLES[idx]
    is_active = (action=="largest" and st.session_state.kpi_focus=="largest") or \
                (action=="communities" and isinstance(st.session_state.kpi_focus,int))
    active_cls = "active" if is_active else ""
    card_html=(f'<div class="kpi-btn {active_cls}" style="background:{bg};border-color:{border};">'
               f'<div class="kl" style="color:{color}">{label}</div>'
               f'<div class="kv" style="color:{color}">{val}</div>'
               f'<div class="ks" style="color:{color}">{sub}</div></div>')
    col.markdown(card_html, unsafe_allow_html=True)
    if action and stats:
        btn_label = f"{'🔍' if is_active else '👁'} {label}"
        if col.button(btn_label, key=f"kpi_{action}_{idx}", use_container_width=True):
            if action == "communities":
                # Cycle through communities on each click
                cur = st.session_state.kpi_focus
                comms = sorted(comm_nodes.keys())
                if isinstance(cur, int) and cur in comms:
                    nxt_idx = (comms.index(cur)+1) % len(comms)
                    st.session_state.kpi_focus = comms[nxt_idx]
                else:
                    st.session_state.kpi_focus = comms[0]
            elif action == "largest":
                if st.session_state.kpi_focus == "largest":
                    st.session_state.kpi_focus = None
                else:
                    st.session_state.kpi_focus = "largest"
            st.session_state.graph_html = None
            st.rerun()

st.markdown("<br>", unsafe_allow_html=True)

# ── FIX 1+3: Network Graph with focus + max_nodes re-render ──────────────────
st.markdown('<div class="sh">🌐 Network Graph</div>', unsafe_allow_html=True)

focus_comm_id = None
highlight_set = None
if stats and partition:
    if isinstance(st.session_state.kpi_focus, int):
        focus_comm_id = st.session_state.kpi_focus
        highlight_set = set(comm_nodes.get(focus_comm_id, []))
        st.caption(f"🎯 Showing Community {focus_comm_id} · {len(highlight_set)} nodes · "
                   f"Other communities dimmed")
    elif st.session_state.kpi_focus == "largest":
        focus_comm_id = largest_comm
        highlight_set = set(comm_nodes.get(largest_comm, []))
        st.caption(f"🎯 Largest cluster: Community {largest_comm} · {len(highlight_set)} nodes highlighted")
    else:
        st.caption("Nodes=subreddits · Color=community · Size=degree · Hover for info · "
                   "Click KPI cards to filter")

if G and partition:
    if st.session_state.graph_html is None:
        with st.spinner(f"Rendering {min(G.number_of_nodes(),max_nodes)} nodes…"):
            st.session_state.graph_html = pyvis_html(
                G, partition, max_nodes, focus_comm_id, highlight_set)
    components.html(st.session_state.graph_html, height=540, scrolling=False)
else:
    st.markdown('<div class="empty-box" style="border-color:#7C3AED66">'
                '<div style="font-size:36px;margin-bottom:10px">🕸️</div>'
                'Load data → Run Analysis → network appears here</div>',
                unsafe_allow_html=True)

st.markdown("<br>", unsafe_allow_html=True)

# ── Charts ────────────────────────────────────────────────────────────────────
if stats:
    top10   = sorted(stats["community_sizes"].items(), key=lambda x:x[1], reverse=True)[:10]
    c_labels= [f"Cluster {k}" for k,_ in top10]
    c_values= [v for _,v in top10]
    c_colors= [PALETTE[int(k)%len(PALETTE)] for k,_ in top10]
else:
    c_labels=c_values=c_colors=[]

cb, cp = st.columns(2)
with cb:
    st.markdown('<div class="sh">📊 Communities by Size</div>', unsafe_allow_html=True)
    if c_values:
        ly=dark_fig(); ly["yaxis"]=dict(autorange="reversed",gridcolor="rgba(255,255,255,0.04)",zeroline=False)
        ly["bargap"]=0.28
        fig=go.Figure(go.Bar(x=c_values,y=c_labels,orientation="h",marker_color=c_colors,
                             text=c_values,textposition="auto",
                             hovertemplate="<b>%{y}</b><br>%{x} nodes<extra></extra>"))
        fig.update_layout(**ly)
        st.plotly_chart(fig, use_container_width=True)
    else:
        st.markdown('<div class="empty-box" style="border-color:#6366F133">Run analysis to populate</div>',
                    unsafe_allow_html=True)

with cp:
    st.markdown('<div class="sh">🥧 Size Distribution</div>', unsafe_allow_html=True)
    if c_values:
        ly2=dark_fig(); ly2["showlegend"]=True
        ly2["legend"]=dict(font=dict(color="#94A3B8",size=11))
        fig2=go.Figure(go.Pie(labels=c_labels,values=c_values,marker_colors=c_colors,
                              hole=0.5,textinfo="percent",hoverinfo="label+value+percent"))
        fig2.update_layout(**ly2)
        st.plotly_chart(fig2, use_container_width=True)
    else:
        st.markdown('<div class="empty-box" style="border-color:#F59E0B33">Run analysis to populate</div>',
                    unsafe_allow_html=True)

st.markdown("<br>", unsafe_allow_html=True)

# ── Influence + Simulation ────────────────────────────────────────────────────
ci, cs = st.columns(2)

with ci:
    st.markdown('<div class="sh">⭐ Top Influential Nodes</div>', unsafe_allow_html=True)
    if centrality:
        mx=max(r["degree"] for r in centrality) or 1
        html_rows=""
        for i,r in enumerate(centrality):
            pct=r["degree"]/mx*100
            html_rows+=(f'<div class="ir"><span class="irr">#{i+1}</span>'
                        f'<span class="irn">r/{r["node"]}</span>'
                        f'<div class="ibw"><div class="ib" style="width:{pct:.0f}%"></div></div>'
                        f'<span class="isc">{r["degree"]}</span></div>')
        st.markdown(html_rows, unsafe_allow_html=True)
    else:
        st.markdown('<div class="empty-box" style="border-color:#7C3AED44">'
                    'Run analysis to rank subreddits</div>', unsafe_allow_html=True)

with cs:
    st.markdown('<div class="sh">🔮 What-If Simulation</div>', unsafe_allow_html=True)
    if G and partition:
        sel=st.selectbox("Node to remove", sorted(G.nodes()), key="sim_sel")
        if st.button("🔥 Simulate Removal", use_container_width=True):
            res=simulate_removal(G, partition, sel)
            if "error" not in res:
                # FIX 2: build graph after removal
                G2=G.copy(); G2.remove_node(sel)
                try:
                    p2=community_louvain.best_partition(G2) if G2.number_of_nodes()>1 else {}
                except Exception:
                    p2={}
                sim_html=pyvis_html(G2, p2, max_nodes=max_nodes)
                st.session_state.sim_result=res
                st.session_state.sim_graph_html=sim_html
            else:
                st.session_state.sim_result=res
                st.session_state.sim_graph_html=None

        res=st.session_state.get("sim_result")
        if res:
            if "error" in res: st.error(res["error"])
            else:
                de=res["new_edges"]-res["old_edges"]
                dc=res["new_communities"]-res["old_communities"]
                dl=res["new_largest"]-res["old_largest"]
                def sc(lbl,val,delta=0):
                    cls="neg" if delta<0 else ("pos" if delta>0 else "")
                    return (f'<div class="sc {cls}"><div class="scl">{lbl}</div>'
                            f'<div class="scv">{val}</div></div>')
                st.info(f"Removed r/{res['removed_node']} · {res['neighbour_count']} links cut")
                st.markdown(f'<div class="sg">'
                            f'{sc("Nodes left",res["new_nodes"])}'
                            f'{sc("Edges removed",abs(de),de)}'
                            f'{sc("Comms before",res["old_communities"])}'
                            f'{sc("Comms after",res["new_communities"],dc)}'
                            f'{sc("Largest before",res["old_largest"])}'
                            f'{sc("Largest after",res["new_largest"],dl)}'
                            f'</div>', unsafe_allow_html=True)
                nbrs=", ".join(res["neighbours"][:6])
                if nbrs: st.caption(f"Affected: {nbrs}{'…' if len(res['neighbours'])>6 else ''}")
    else:
        st.markdown('<div class="empty-box" style="border-color:#EC489944">'
                    'Load data and run analysis first</div>', unsafe_allow_html=True)

# ── FIX 2: Show graph after simulation ───────────────────────────────────────
sim_html=st.session_state.get("sim_graph_html")
if sim_html:
    res=st.session_state.get("sim_result",{})
    removed=res.get("removed_node","")
    st.markdown("<br>", unsafe_allow_html=True)
    st.markdown(f'<div class="sh">📉 Graph After Removing r/{removed}</div>',
                unsafe_allow_html=True)
    st.caption("Network structure after node removal — communities re-detected with Louvain")
    components.html(sim_html, height=500, scrolling=False)

st.markdown("<br><div style='text-align:center;color:#1E293B;font-size:12px;"
            "border-top:1px solid #ffffff08;padding-top:16px'>"
            "Reddit Community Intelligence · Streamlit · NetworkX · Plotly · PyVis</div>",
            unsafe_allow_html=True)
