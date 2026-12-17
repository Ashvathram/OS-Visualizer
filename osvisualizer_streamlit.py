"""OS Concepts Visualizer - Streamlit version.

Run with:  streamlit run osvisualizer_streamlit.py
"""
import math

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.lines import Line2D
import networkx as nx
import pandas as pd
import streamlit as st

from os_simulation import (Process, SchedulerFCFS, SchedulerRR, MemoryManager,
                           DeadlockManager, color_for_pid)

st.set_page_config(page_title="OS Concepts Visualizer", layout="wide")

# Limits keep every simulation small enough to finish instantly
MAX_ARRIVAL, MAX_BURST, MAX_MEMORY_KB, MAX_PROCESSES = 200, 50, 65536, 10

# =============================================================================
# Light / dark theme
# =============================================================================
# Each visitor chooses Light, Dark or System in Streamlit's own menu
# (top-right ⋮ → Settings); the charts follow whichever theme their browser uses.
CHART_THEMES = {
    "light": {"BG": "#FFFFFF", "TEXT": "#202226", "MUTED": "#6E727A", "BORDER": "#E0E0DB",
              "FREE": "#F8F8F6", "IDLE": "#E8E8E4", "DANGER": "#C43A30", "DANGER_BG": "#FCECEA"},
    "dark": {"BG": "#0E1117", "TEXT": "#E7E8EB", "MUTED": "#9EA2AA", "BORDER": "#3A3D44",
             "FREE": "#1F232B", "IDLE": "#2E323A", "DANGER": "#F07064", "DANGER_BG": "#462423"},
}
MODE = "dark" if getattr(st.context.theme, "type", None) == "dark" else "light"

_c = CHART_THEMES[MODE]
CHART_BG, TEXT, MUTED, BORDER = _c["BG"], _c["TEXT"], _c["MUTED"], _c["BORDER"]
FREE, IDLE, DANGER, DANGER_BG = _c["FREE"], _c["IDLE"], _c["DANGER"], _c["DANGER_BG"]
ON_COLOR = "white"  # text on process-coloured fills, in both themes

_installed = {f.name for f in font_manager.fontManager.ttflist}
plt.rcParams.update({
    "font.family": [f for f in ("Segoe UI", "Helvetica Neue", "Arial") if f in _installed] + ["DejaVu Sans"],
    "font.size": 10,
    "text.color": TEXT,
    "axes.edgecolor": BORDER,
    "axes.labelcolor": MUTED,
    "xtick.color": MUTED,
    "ytick.color": MUTED,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.spines.left": False,
    "figure.facecolor": CHART_BG,
    "axes.facecolor": CHART_BG,
    "savefig.facecolor": CHART_BG,
})

PAGES = ["Overview", "CPU scheduling", "Memory", "Deadlock detection"]
COLUMNS = ["PID", "Arrival", "Burst", "Memory (KB)"]
DEFAULT_PROCESSES = pd.DataFrame(
    [[1, 0, 5, 200], [2, 2, 4, 300], [3, 4, 2, 100], [4, 6, 3, 250]], columns=COLUMNS)

# Also covers a stale page name left in an open browser tab after the app changed
if st.session_state.get("page") not in PAGES:
    st.session_state.page = PAGES[0]


def go_to(page):
    st.session_state.page = page


def mpl_color(pid):
    return tuple(c / 255 for c in color_for_pid(pid))


def show_fig(fig, **kwargs):
    st.pyplot(fig, clear_figure=True, **kwargs)
    plt.close(fig)


# =============================================================================
# Sidebar: navigation and the process table shared by every page
# =============================================================================
# Wide enough for all four columns of the process table
st.markdown("<style>section[data-testid='stSidebar']{min-width:340px}</style>", unsafe_allow_html=True)
st.sidebar.markdown("### OS Concepts Visualizer")
st.sidebar.radio("Page", PAGES, key="page", label_visibility="collapsed")
st.sidebar.divider()
st.sidebar.markdown("**Processes**")
st.sidebar.caption(f"Edit cells, or add and remove rows (up to {MAX_PROCESSES}).")
edited = st.sidebar.data_editor(
    DEFAULT_PROCESSES, key="process_table", num_rows="dynamic", hide_index=True,
    column_config={
        "PID": st.column_config.NumberColumn("PID", min_value=1, max_value=99, step=1, format="%d", width=45),
        "Arrival": st.column_config.NumberColumn("Arrive", min_value=0, max_value=MAX_ARRIVAL, step=1, format="%d",
                                                 width=55, help="Arrival time"),
        "Burst": st.column_config.NumberColumn("Burst", min_value=1, max_value=MAX_BURST, step=1, format="%d",
                                               width=55, help="CPU time needed"),
        "Memory (KB)": st.column_config.NumberColumn("KB", min_value=1, max_value=MAX_MEMORY_KB, step=1, format="%d",
                                                     width=60, help="Memory needed, in KB"),
    })


def process_input(df):
    """Validate the edited table. Returns (rows, errors); invalid rows are dropped."""
    errors, rows, seen = [], [], set()
    df = df.dropna(how="all")
    if len(df) > MAX_PROCESSES:
        errors.append(f"Only the first {MAX_PROCESSES} processes are used.")
        df = df.head(MAX_PROCESSES)
    limits = {"PID": (1, 99), "Arrival": (0, MAX_ARRIVAL), "Burst": (1, MAX_BURST),
              "Memory (KB)": (1, MAX_MEMORY_KB)}
    for n, (_, r) in enumerate(df.iterrows(), start=1):
        if r.isna().any():
            errors.append(f"Row {n} is incomplete and was ignored.")
            continue
        problem = None
        for col, (lo, hi) in limits.items():
            v = float(r[col])
            if v != math.floor(v):
                problem = f"{col} must be a whole number"
            elif not lo <= v <= hi:
                problem = f"{col} must be between {lo} and {hi}"
            if problem:
                break
        if problem:
            errors.append(f"Row {n}: {problem}; row ignored.")
            continue
        row = {k: int(r[k]) for k in COLUMNS}
        if row["PID"] in seen:
            errors.append(f"Row {n}: PID {row['PID']} is used twice; row ignored.")
            continue
        seen.add(row["PID"])
        rows.append(row)
    return rows, errors


process_rows, input_errors = process_input(edited)
for e in input_errors:
    st.sidebar.warning(e)
st.sidebar.divider()
st.sidebar.caption("Light or dark theme: open the ⋮ menu at the top right, then Settings.")


def make_processes():
    return [Process(r["PID"], r["Arrival"], r["Burst"], r["Memory (KB)"]) for r in process_rows]


def require_processes():
    if not process_rows:
        st.info("Add at least one valid process in the sidebar.")
        st.stop()


# =============================================================================
# Overview
# =============================================================================
page = st.session_state.page

if page == "Overview":
    st.title("OS Concepts Visualizer")
    st.write("Three core operating-system mechanisms, simulated step by step. "
             "The process table in the sidebar is shared by every page.")
    st.write("")
    cols = st.columns(3, gap="large")
    blurbs = [
        ("CPU scheduling", "First-Come First-Served and Round Robin, with a Gantt chart, "
                           "waiting and turnaround times, and a time slider to step through a run."),
        ("Memory", "First-fit contiguous allocation. Blocks are split on allocation and "
                   "neighbouring holes are merged when memory is freed."),
        ("Deadlock detection", "Build a resource allocation graph by requesting and releasing "
                               "resources, and see which processes are deadlocked."),
    ]
    for col, (title, blurb) in zip(cols, blurbs):
        with col:
            st.subheader(title)
            st.write(blurb)
            st.button("Open", key=f"open_{title}", on_click=go_to, args=(title,))

# =============================================================================
# CPU scheduling
# =============================================================================
elif page == "CPU scheduling":
    st.title("CPU scheduling")
    require_processes()

    c1, c2, _ = st.columns([2, 1, 2])
    algo = c1.radio("Algorithm", ["FCFS", "Round Robin"], horizontal=True)
    tq = int(c2.number_input("Time quantum", min_value=1, max_value=20, value=2,
                             disabled=algo != "Round Robin"))

    def make_scheduler():
        procs = make_processes()
        return SchedulerFCFS(procs) if algo == "FCFS" else SchedulerRR(procs, tq)

    scheduler = make_scheduler()
    while not scheduler.tick():
        pass
    end_time = scheduler.current_time

    # Gantt chart
    st.markdown("**Gantt chart**")
    fig, ax = plt.subplots(figsize=(10, 1.25))
    boundaries = {0, end_time}
    for label, start, end in scheduler.gantt_chart:
        idle = label == "IDLE"
        ax.barh(0, end - start, left=start, height=0.8, color=IDLE if idle else mpl_color(label),
                edgecolor=CHART_BG, linewidth=1.5)
        if (end - start) / max(end_time, 1) >= 0.035:
            ax.text((start + end) / 2, 0, "idle" if idle else f"P{label}", ha="center", va="center",
                    fontsize=9, fontweight="bold", color=MUTED if idle else ON_COLOR)
        boundaries.update((start, end))
    ticks = sorted(boundaries)
    min_gap = end_time / 40
    shown = [t for i, t in enumerate(ticks) if i == 0 or t == end_time or t - ticks[i - 1] >= min_gap]
    ax.set_xticks(shown)
    ax.set_xlim(0, max(end_time, 1))
    ax.set_ylim(-0.5, 0.5)
    ax.set_yticks([])
    ax.tick_params(axis="x", length=0, pad=6)
    ax.spines["bottom"].set_visible(False)
    show_fig(fig)

    # Results
    done = sorted(scheduler.terminated_processes, key=lambda p: p.pid)
    table = pd.DataFrame([{
        "Process": f"P{p.pid}", "Arrival": p.arrival_time, "Burst": p.burst_time,
        "Finish": p.arrival_time + p.turnaround_time,
        "Waiting": p.waiting_time, "Turnaround": p.turnaround_time,
    } for p in done])
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Average waiting", f"{table['Waiting'].mean():.2f}")
    m2.metric("Average turnaround", f"{table['Turnaround'].mean():.2f}")
    busy = sum(e - s for l, s, e in scheduler.gantt_chart if l != "IDLE")
    m3.metric("CPU utilisation", f"{100 * busy / end_time:.0f}%")
    m4.metric("Finished at", f"t = {end_time}")
    st.dataframe(table, hide_index=True, width="stretch")

    # Step-through
    st.markdown("**Step through**")
    t = st.slider("Time", 0, end_time, 0, label_visibility="collapsed")
    step = make_scheduler()
    for _ in range(t):
        step.tick()
    s1, s2, s3 = st.columns(3)
    with s1:
        st.caption("Ran during the last time unit")
        last = next((l for l, s, e in step.gantt_chart if s <= t - 1 < e), None) if t else None
        st.write("—" if last is None else ("idle" if last == "IDLE" else f"P{last}"))
    with s2:
        st.caption("Ready queue")
        st.write(", ".join(f"P{p.pid} ({p.remaining_time} left)" for p in step.ready_queue) or "empty")
    with s3:
        st.caption("Completed")
        st.write(", ".join(f"P{p.pid}" for p in step.terminated_processes) or "none")
    st.caption(f"State at t = {t}, after {t} time unit{'s' if t != 1 else ''} have run.")

# =============================================================================
# Memory
# =============================================================================
elif page == "Memory":
    st.title("Memory")
    st.caption("First-fit contiguous allocation")
    require_processes()

    total_memory = int(st.number_input("Total memory (KB)", min_value=64, max_value=MAX_MEMORY_KB,
                                       value=1024, step=64))
    if st.session_state.get("mem_total") != total_memory:
        if "mem_total" in st.session_state:
            st.info("Total memory changed, so memory was reset.")
        st.session_state.mem_total = total_memory
        st.session_state.memory_manager = MemoryManager(total_memory)
    mm = st.session_state.memory_manager

    by_pid = {r["PID"]: r for r in process_rows}
    allocated = sorted({pid for _, _, pid in mm.blocks if pid is not None})
    # Include processes removed from the table that still hold memory, so they can be freed
    choices = sorted(set(by_pid) | set(allocated))

    c1, c2 = st.columns(2)
    mem_pid = c1.selectbox("Process", choices, format_func=lambda p: f"P{p}" + ("" if p in by_pid else " (removed)"))
    default_size = by_pid[mem_pid]["Memory (KB)"] if mem_pid in by_pid else 1
    mem_size = int(c2.number_input("Size (KB)", min_value=1, max_value=MAX_MEMORY_KB, value=default_size,
                                   key=f"mem_size_{mem_pid}_{default_size}"))

    b1, b2, b3, b4, _ = st.columns([1, 1, 1, 1, 2])
    if b1.button("Allocate", type="primary", width="stretch", disabled=mem_pid not in by_pid):
        if mm.owns(mem_pid):
            st.warning(f"P{mem_pid} already has memory. Free it first.")
        else:
            addr = mm.allocate_first_fit(mem_size, mem_pid)
            if addr != -1:
                st.success(f"P{mem_pid} got {mem_size} KB at address {addr}.")
            else:
                holes = [s for _, s, p in mm.blocks if p is None]
                st.error(f"No single free block can hold {mem_size} KB "
                         f"(largest hole is {max(holes) if holes else 0} KB).")
    if b2.button("Free", width="stretch"):
        if mm.free(mem_pid):
            st.info(f"Freed P{mem_pid}. Neighbouring holes were merged.")
        else:
            st.warning(f"P{mem_pid} has no memory allocated.")
    if b3.button("Allocate all", width="stretch"):
        results = []
        for pid, r in by_pid.items():
            if mm.owns(pid):
                continue
            addr = mm.allocate_first_fit(r["Memory (KB)"], pid)
            results.append(f"P{pid} at {addr}" if addr != -1 else f"P{pid} did not fit")
        st.info("; ".join(results) if results else "Every process already has memory.")
    if b4.button("Reset", width="stretch"):
        mm.reset()

    # Memory map
    fig, ax = plt.subplots(figsize=(10, 1.1))
    for start, size, pid in mm.blocks:
        free = pid is None
        ax.barh(0, size, left=start, height=0.8, color=FREE if free else mpl_color(pid),
                edgecolor=BORDER if free else CHART_BG, linewidth=1.2)
        if size / mm.total_memory >= 0.06:
            ax.text(start + size / 2, 0, f"free\n{size} KB" if free else f"P{pid}\n{size} KB",
                    ha="center", va="center", fontsize=8, color=MUTED if free else ON_COLOR)
    starts = sorted({s for s, _, _ in mm.blocks} | {mm.total_memory})
    min_gap = mm.total_memory / 30
    ticks = [s for i, s in enumerate(starts) if i == 0 or s == mm.total_memory or s - starts[i - 1] >= min_gap]
    ax.set_xticks(ticks)
    ax.set_xlim(0, mm.total_memory)
    ax.set_ylim(-0.5, 0.5)
    ax.set_yticks([])
    ax.tick_params(axis="x", length=0, pad=6, labelsize=8)
    ax.spines["bottom"].set_visible(False)
    ax.set_xlabel("Address (KB)", fontsize=8)
    show_fig(fig)

    holes = [size for _, size, pid in mm.blocks if pid is None]
    free_total = sum(holes)
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Used", f"{mm.used_memory()} KB")
    m2.metric("Free", f"{free_total} KB")
    m3.metric("Free holes", len(holes))
    m4.metric("Largest hole", f"{max(holes) if holes else 0} KB")
    if len(holes) > 1:
        st.caption(f"External fragmentation: {free_total} KB is free in total, but the largest "
                   f"single request that can succeed is {max(holes)} KB.")
    st.dataframe(pd.DataFrame([{"Start": s, "End": s + size, "Size (KB)": size,
                                "Owner": "free" if pid is None else f"P{pid}"}
                               for s, size, pid in mm.blocks]),
                 hide_index=True, width="stretch")

# =============================================================================
# Deadlock detection
# =============================================================================
elif page == "Deadlock detection":
    st.title("Deadlock detection")
    st.caption("Resource allocation graph with one instance of each resource")
    require_processes()

    num_resources = int(st.number_input("Number of resources", min_value=1, max_value=8, value=2))
    if st.session_state.get("dl_resources") != num_resources:
        if "dl_resources" in st.session_state:
            st.info("Number of resources changed, so the graph was reset.")
        st.session_state.dl_resources = num_resources
        st.session_state.deadlock_manager = DeadlockManager(num_resources)
    dm = st.session_state.deadlock_manager
    pids = [r["PID"] for r in process_rows]

    # Processes removed from the table release everything they held
    for pid in {d["held_by"] for d in dm.resources.values()} | {p for d in dm.resources.values() for p in d["requests"]}:
        if pid is not None and pid not in pids:
            dm.release(pid)

    c1, c2 = st.columns(2)
    req_pid = c1.selectbox("Process", pids, format_func=lambda p: f"P{p}")
    req_rid = c2.selectbox("Resource", list(range(num_resources)), format_func=lambda r: f"R{r}")
    b1, b2, b3, b4, _ = st.columns([1, 1, 1.3, 1, 1.5])
    if b1.button("Request", type="primary", width="stretch"):
        if dm.request(req_pid, req_rid):
            st.success(f"P{req_pid} holds R{req_rid}.")
        else:
            st.warning(f"R{req_rid} is held by P{dm.resources[req_rid]['held_by']}, so P{req_pid} waits.")
    if b2.button("Release all", width="stretch",
                 help="Release every resource this process holds and cancel its pending requests"):
        granted = dm.release(req_pid)
        st.info(f"P{req_pid} released its resources."
                + (f" Now granted to {', '.join(f'P{p}' for p in granted)}." if granted else ""))
    demo_ok = len(pids) >= 2 and num_resources >= 2
    if b3.button("Load example deadlock", width="stretch", disabled=not demo_ok,
                 help="The first process holds R0 and wants R1; the second holds R1 and wants R0"):
        dm.reset()
        a, b = pids[0], pids[1]
        dm.request(a, 0)
        dm.request(b, 1)
        dm.request(a, 1)
        dm.request(b, 0)
    if b4.button("Clear", width="stretch"):
        dm.reset()

    dm.detect_deadlock()
    dead = set(dm.deadlocked_pids)
    if dead:
        st.error(f"Deadlock: {', '.join(f'P{p}' for p in sorted(dead))} can never proceed.")
    else:
        st.success("No deadlock.")

    # Graph: processes on the left, resources on the right
    G = nx.DiGraph()
    n_p = len(pids)
    span = max(n_p - 1, 1)
    pos = {f"P{pid}": (0, -i) for i, pid in enumerate(pids)}
    for rid in range(num_resources):
        pos[f"R{rid}"] = (1, -(rid * span / (num_resources - 1)) if num_resources > 1 else -(n_p - 1) / 2)
    G.add_nodes_from(pos)
    holds, waits = [], []
    for rid, data in dm.resources.items():
        if data["held_by"] is not None:
            holds.append((f"R{rid}", f"P{data['held_by']}"))
        waits.extend((f"P{p}", f"R{rid}") for p in data["requests"])
    G.add_edges_from(holds + waits)

    fig, ax = plt.subplots(figsize=(6.5, max(3.0, 1.15 * max(n_p, num_resources))), dpi=110)
    p_nodes = [f"P{p}" for p in pids]
    r_nodes = [f"R{r}" for r in range(num_resources)]
    common = dict(ax=ax, node_size=1300, linewidths=1.6)
    nx.draw_networkx_nodes(G, pos, nodelist=p_nodes, node_shape="o",
                           node_color=[DANGER_BG if int(n[1:]) in dead else CHART_BG for n in p_nodes],
                           edgecolors=[DANGER if int(n[1:]) in dead else TEXT for n in p_nodes], **common)
    nx.draw_networkx_nodes(G, pos, nodelist=r_nodes, node_shape="s", node_color=CHART_BG,
                           edgecolors=[DANGER if dm.resources[int(n[1:])]["held_by"] in dead else TEXT for n in r_nodes],
                           **common)
    nx.draw_networkx_labels(G, pos, ax=ax, font_weight="bold", font_size=10,
                            font_color=TEXT)
    edge_kw = dict(ax=ax, arrows=True, arrowsize=16, node_size=1300, width=1.6,
                   connectionstyle="arc3,rad=0.06", arrowstyle="-|>")
    nx.draw_networkx_edges(G, pos, edgelist=holds,
                           edge_color=[DANGER if int(v[1:]) in dead else TEXT for _, v in holds], **edge_kw)
    nx.draw_networkx_edges(G, pos, edgelist=waits, style="dashed",
                           edge_color=[DANGER if int(u[1:]) in dead else MUTED for u, _ in waits], **edge_kw)
    ax.legend(handles=[Line2D([], [], color=TEXT, lw=1.6, label="holds (resource → process)"),
                       Line2D([], [], color=MUTED, lw=1.6, ls="--", label="waits for (process → resource)")],
              loc="upper center", bbox_to_anchor=(0.5, -0.02), ncol=2, frameon=False, fontsize=9)
    ax.margins(x=0.25, y=0.12)
    ax.axis("off")
    fig.tight_layout()
    show_fig(fig, width="content")
