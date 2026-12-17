# OS Visualizer

Interactive simulations of three core operating-system mechanisms:

- **CPU scheduling**: First-Come First-Served and Round Robin, with a Gantt chart, waiting and turnaround times, and step-by-step playback.
- **Memory allocation**: first-fit contiguous allocation, with block splitting and hole coalescing.
- **Deadlock detection**: a resource allocation graph with single-instance resources; deadlocked processes are found by graph reduction.

The process table is editable, so you can try your own arrival times, burst times and memory sizes.

## Two versions

| File | What it is |
|---|---|
| `osvisualizer_streamlit.py` | Web app (Streamlit) |
| `osvisualizer.py` | Desktop app (pygame) |
| `os_simulation.py` | Simulation logic shared by both |

## Running locally

```bash
python -m venv .venv
.venv/Scripts/activate          # Windows; use source .venv/bin/activate elsewhere
pip install -r requirements.txt
streamlit run osvisualizer_streamlit.py
```

For the desktop version, also install pygame:

```bash
pip install -r requirements-desktop.txt
python osvisualizer.py
```

Desktop shortcuts: Space runs or pauses, → steps one time unit, R resets, T switches light and dark.

In the web app, choose a light or dark theme from the ⋮ menu → Settings.
