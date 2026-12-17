"""OS Concepts Visualizer (pygame).

CPU scheduling (FCFS / Round Robin), first-fit memory allocation and
resource-allocation-graph deadlock detection in one window.

Processes are editable: click any Arrival, Burst or Memory value in the
process table (before a run, or after Reset) and type a new number.

Keyboard: Space = run/pause, Right arrow = step, R = reset, T = light/dark theme.
While editing a value: Enter = save, Tab = save and go to the next value, Esc = cancel.
"""
import math
import sys

# Use real pixels under Windows display scaling (125% / 150%); otherwise
# Windows stretches the window and it no longer fits the screen.
if sys.platform == "win32":
    try:
        import ctypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

import pygame

from os_simulation import (Process, SchedulerFCFS, SchedulerRR, MemoryManager,
                           DeadlockManager, color_for_pid)

pygame.init()

# =============================================================================
# Canvas, window and scaling
# =============================================================================
SCREEN_WIDTH, SCREEN_HEIGHT = 1600, 900

# Everything is drawn on a fixed canvas that is scaled to fit the (resizable)
# window; mouse positions are mapped back to canvas coordinates.
screen = pygame.Surface((SCREEN_WIDTH, SCREEN_HEIGHT))


def _initial_window_size():
    try:
        desk_w, desk_h = pygame.display.get_desktop_sizes()[0]
    except Exception:
        info = pygame.display.Info()
        desk_w, desk_h = info.current_w, info.current_h
    scale = min(1.0, desk_w * 0.95 / SCREEN_WIDTH, desk_h * 0.85 / SCREEN_HEIGHT)
    return int(SCREEN_WIDTH * scale), int(SCREEN_HEIGHT * scale)


window = pygame.display.set_mode(_initial_window_size(), pygame.RESIZABLE)
pygame.display.set_caption("OS Concepts Visualizer")
clock = pygame.time.Clock()
_view = {"scale": 1.0, "offset": (0, 0)}

# =============================================================================
# Themes
# =============================================================================
THEMES = {
    "light": dict(
        BG=(244, 244, 241), SURFACE=(255, 255, 255), BORDER=(224, 224, 219),
        DIVIDER=(236, 236, 232), TEXT=(32, 34, 38), MUTED=(110, 114, 122),
        FAINT=(165, 168, 174), INK=(32, 34, 38), INK_HOVER=(64, 67, 74),
        HOVER=(245, 245, 242), DANGER=(196, 58, 48), DANGER_BG=(252, 236, 234),
        OK=(45, 122, 62), OK_BG=(232, 244, 235), IDLE_FILL=(232, 232, 228),
        FREE_FILL=(248, 248, 246), FIELD=(255, 255, 255), FOCUS=(37, 99, 235),
    ),
    "dark": dict(
        BG=(22, 23, 26), SURFACE=(32, 34, 38), BORDER=(54, 57, 63),
        DIVIDER=(45, 47, 53), TEXT=(231, 232, 235), MUTED=(158, 162, 170),
        FAINT=(104, 108, 116), INK=(231, 232, 235), INK_HOVER=(200, 202, 207),
        HOVER=(42, 44, 50), DANGER=(240, 112, 100), DANGER_BG=(70, 36, 35),
        OK=(112, 200, 132), OK_BG=(29, 55, 39), IDLE_FILL=(52, 54, 60),
        FREE_FILL=(39, 41, 46), FIELD=(24, 25, 29), FOCUS=(110, 160, 255),
    ),
}
ON_COLOR = (255, 255, 255)  # text on process-coloured fills, in both themes
theme_name = "light"


def apply_theme(name):
    """Swap the module-level colour names used by every drawing function."""
    global theme_name
    theme_name = name
    globals().update(THEMES[name])


apply_theme("light")


def _font(size, bold=False):
    # pygame's font lookup resolves "segoeui" to Segoe UI *Light* on Windows,
    # so load the exact Regular / Semibold files when they exist.
    import os
    win_fonts = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
    exact = os.path.join(win_fonts, "seguisb.ttf" if bold else "segoeui.ttf")
    if os.path.exists(exact):
        return pygame.font.Font(exact, size)
    for name in ("helveticaneue", "helvetica", "arial", "dejavusans"):
        path = pygame.font.match_font(name, bold=bold)
        if path:
            return pygame.font.Font(path, size)
    return pygame.font.Font(None, round(size * 1.35))


F_TITLE = _font(20, bold=True)
F_H2 = _font(17, bold=True)
F_LABEL = _font(12, bold=True)
F_BODY = _font(15)
F_BODY_B = _font(15, bold=True)
F_SMALL = _font(13)
F_CHIP = _font(16, bold=True)
F_CHIP_SUB = _font(12)


def blend(color, other, t):
    return tuple(round(a + (b - a) * t) for a, b in zip(color, other))


def present():
    """Scale the canvas into the window (keeping aspect ratio) and show it."""
    win = pygame.display.get_surface()
    ww, wh = win.get_size()
    if ww <= 0 or wh <= 0:  # minimised
        return
    scale = min(ww / SCREEN_WIDTH, wh / SCREEN_HEIGHT)
    size = (max(1, round(SCREEN_WIDTH * scale)), max(1, round(SCREEN_HEIGHT * scale)))
    offset = ((ww - size[0]) // 2, (wh - size[1]) // 2)
    _view["scale"], _view["offset"] = scale, offset
    win.fill(BG)
    if size == (SCREEN_WIDTH, SCREEN_HEIGHT):
        win.blit(screen, offset)
    else:
        win.blit(pygame.transform.smoothscale(screen, size), offset)
    pygame.display.flip()


def to_canvas(pos):
    scale, (ox, oy) = _view["scale"], _view["offset"]
    if scale <= 0:
        return (-1, -1)
    return ((pos[0] - ox) / scale, (pos[1] - oy) / scale)


# =============================================================================
# Drawing helpers
# =============================================================================
def text(s, font, color, x, y, anchor="topleft"):
    surf = font.render(str(s), True, color)
    rect = surf.get_rect(**{anchor: (round(x), round(y))})
    screen.blit(surf, rect)
    return rect


def card(x, y, w, h, title=None, subtitle=None):
    pygame.draw.rect(screen, SURFACE, (x, y, w, h), border_radius=10)
    pygame.draw.rect(screen, BORDER, (x, y, w, h), 1, border_radius=10)
    if title:
        text(title, F_H2, TEXT, x + 20, y + 16)
    if subtitle:
        text(subtitle, F_SMALL, MUTED, x + 20, y + 40)


def section_label(s, x, y):
    text(s.upper(), F_LABEL, MUTED, x, y)


def dashed_line(color, start, end, width=2, dash=8, gap=6):
    x1, y1 = start
    x2, y2 = end
    length = math.hypot(x2 - x1, y2 - y1)
    if length == 0:
        return
    dx, dy = (x2 - x1) / length, (y2 - y1) / length
    pos = 0.0
    while pos < length:
        seg_end = min(pos + dash, length)
        pygame.draw.line(screen, color, (x1 + dx * pos, y1 + dy * pos),
                         (x1 + dx * seg_end, y1 + dy * seg_end), width)
        pos += dash + gap


def arrow(color, start, end, dashed=False, width=2, head=11):
    """Line from start to end with an arrowhead at end."""
    angle = math.atan2(end[1] - start[1], end[0] - start[0])
    base = (end[0] - head * math.cos(angle), end[1] - head * math.sin(angle))
    if dashed:
        dashed_line(color, start, base, width)
    else:
        pygame.draw.line(screen, color, start, base, width)
    left = (end[0] - head * math.cos(angle - 0.42), end[1] - head * math.sin(angle - 0.42))
    right = (end[0] - head * math.cos(angle + 0.42), end[1] - head * math.sin(angle + 0.42))
    pygame.draw.polygon(screen, color, [end, left, right])


class UI:
    """Immediate-mode widgets: drawn every frame; clicks are resolved against
    the rectangles registered in the previous frame."""

    def __init__(self):
        self.buttons = {}
        self.mouse = (-1, -1)

    def begin_frame(self, mouse):
        self.buttons = {}
        self.mouse = mouse

    def region(self, key, rect, enabled=True):
        """Register a clickable area without drawing anything."""
        rect = pygame.Rect(rect)
        self.buttons[key] = (rect, enabled)
        return rect

    def hovered(self, rect):
        return pygame.Rect(rect).collidepoint(self.mouse)

    def button(self, key, rect, label, kind="secondary", enabled=True, selected=False, font=None):
        rect = pygame.Rect(rect)
        hover = enabled and rect.collidepoint(self.mouse)
        if kind == "primary" or selected:
            fill = INK_HOVER if hover else INK
            border, fg = fill, SURFACE
        else:
            fill = HOVER if hover else SURFACE
            border, fg = BORDER, TEXT
        if not enabled:
            fill, border, fg = SURFACE, DIVIDER, FAINT
        pygame.draw.rect(screen, fill, rect, border_radius=6)
        pygame.draw.rect(screen, border, rect, 1, border_radius=6)
        font = font or (F_BODY_B if kind == "primary" else F_BODY)
        text(label, font, fg, rect.centerx, rect.centery, "center")
        self.buttons[key] = (rect, enabled)
        return rect

    def hit(self, pos):
        for key, (rect, enabled) in self.buttons.items():
            if enabled and rect.collidepoint(pos):
                return key
        return None


# =============================================================================
# Application state
# =============================================================================
DEFAULT_PROCESSES = [  # arrival, burst, memory (KB); PIDs are the row numbers
    [0, 5, 200],
    [2, 4, 300],
    [4, 2, 100],
    [6, 3, 250],
]
FIELDS = ["arrival", "burst", "memory"]
LIMITS = {"arrival": (0, 99), "burst": (1, 30), "memory": (1, 1024)}
FIELD_NAMES = {"arrival": "Arrival", "burst": "Burst", "memory": "Memory"}
MAX_PROCESSES = 8
TOTAL_MEMORY = 1024
QUANTUM_RANGE = (1, 10)
TICK_MS = 500           # real time per simulated time unit while running
DL_PROCESSES = [1, 2, 3]
DL_RESOURCES = 2


class App:
    def __init__(self):
        self.algo = "FCFS"
        self.quantum = 2
        self.rows = [list(r) for r in DEFAULT_PROCESSES]
        self.editing = None      # (row index, field name) being edited
        self.edit_buffer = ""
        self.notice = ""         # feedback shown above the process table
        self.memory = MemoryManager(TOTAL_MEMORY)
        self.deadlock = DeadlockManager(DL_RESOURCES)
        self.dl_message = "Use the actions below to build the graph."
        self.reset_run()

    # --- Process table editing ---------------------------------------------
    @property
    def can_edit(self):
        return self.scheduler is None

    def make_processes(self):
        return [Process(i + 1, a, b, m) for i, (a, b, m) in enumerate(self.rows)]

    def start_edit(self, row, field):
        if not self.can_edit:
            self.notice = "Reset the run to edit processes."
            return
        self.commit_edit()       # may set a notice if the previous value was invalid
        self.editing = (row, field)
        self.edit_buffer = ""   # start empty: typing replaces the value

    def commit_edit(self, move=False):
        if self.editing is None:
            return
        row, field = self.editing
        self.editing = None
        if self.edit_buffer:
            value = int(self.edit_buffer)
            lo, hi = LIMITS[field]
            if lo <= value <= hi:
                self.rows[row][FIELDS.index(field)] = value
                self.notice = ""
            else:
                self.notice = f"{FIELD_NAMES[field]} must be between {lo} and {hi}; kept the old value."
        if move:
            i = row * len(FIELDS) + FIELDS.index(field) + 1
            if i < len(self.rows) * len(FIELDS):
                self.editing = (i // len(FIELDS), FIELDS[i % len(FIELDS)])
                self.edit_buffer = ""

    def cancel_edit(self):
        self.editing = None
        self.edit_buffer = ""

    def edit_key(self, event):
        """Handle a key press while a value is being edited."""
        if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            self.commit_edit()
        elif event.key == pygame.K_TAB:
            self.commit_edit(move=True)
        elif event.key == pygame.K_ESCAPE:
            self.cancel_edit()
        elif event.key == pygame.K_BACKSPACE:
            self.edit_buffer = self.edit_buffer[:-1]
        elif event.unicode.isdigit() and len(self.edit_buffer) < 4:
            self.edit_buffer = (self.edit_buffer + event.unicode).lstrip("0") or "0"

    def add_process(self):
        if self.can_edit and len(self.rows) < MAX_PROCESSES:
            self.commit_edit()
            last_arrival = self.rows[-1][0] if self.rows else 0
            self.rows.append([min(last_arrival + 1, LIMITS["arrival"][1]), 3, 100])

    def remove_process(self, row):
        if self.can_edit and len(self.rows) > 1:
            self.cancel_edit()
            del self.rows[row]   # later processes are renumbered

    def restore_defaults(self):
        if self.can_edit:
            self.cancel_edit()
            self.rows = [list(r) for r in DEFAULT_PROCESSES]
            self.notice = ""

    def change_quantum(self, delta):
        q = max(QUANTUM_RANGE[0], min(QUANTUM_RANGE[1], self.quantum + delta))
        if q != self.quantum:
            self.quantum = q
            self.reset_run()

    # --- CPU scheduling / memory -------------------------------------------
    def reset_run(self):
        self.scheduler = None
        self.paused = True
        self.elapsed = 0
        self.rejected = []
        self.memory.reset()

    def start_run(self):
        self.commit_edit()
        self.notice = ""
        self.memory.reset()
        procs = self.make_processes()
        # A process larger than all of memory could never be loaded
        self.rejected = [p.pid for p in procs if p.memory_required > self.memory.total_memory]
        procs = [p for p in procs if p.pid not in self.rejected]
        free = lambda p: self.memory.free(p.pid)
        admit = lambda p: self.memory.allocate_first_fit(p.memory_required, p.pid) != -1
        if self.algo == "FCFS":
            self.scheduler = SchedulerFCFS(procs, on_terminate=free, admit=admit)
        else:
            self.scheduler = SchedulerRR(procs, self.quantum, on_terminate=free, admit=admit)
        self.elapsed = 0

    @property
    def done(self):
        return self.scheduler is not None and self.scheduler.is_done()

    def set_algo(self, algo):
        if algo != self.algo:
            self.algo = algo
            self.reset_run()

    def toggle_run(self):
        if self.scheduler is None:
            self.start_run()
            self.paused = False
        elif not self.done:
            self.paused = not self.paused
            self.elapsed = 0

    def step(self):
        if self.scheduler is None:
            self.start_run()
        if not self.done:
            self.scheduler.tick()
        self.paused = True

    def update(self, dt):
        if self.scheduler is None or self.paused or self.done:
            return
        self.elapsed += dt
        while self.elapsed >= TICK_MS and not self.done:
            self.elapsed -= TICK_MS
            self.scheduler.tick()
        if self.done:
            self.paused = True

    # --- Deadlock -----------------------------------------------------------
    def request(self, pid, rid):
        if self.deadlock.request(pid, rid):
            self.dl_message = f"P{pid} holds R{rid}."
        else:
            holder = self.deadlock.resources[rid]["held_by"]
            self.dl_message = f"R{rid} is held by P{holder}, so P{pid} waits for it."

    def release(self, pid):
        held = [r for r, d in self.deadlock.resources.items() if d["held_by"] == pid]
        waiting = [r for r, d in self.deadlock.resources.items() if pid in d["requests"]]
        granted = self.deadlock.release(pid)
        if not held and not waiting:
            self.dl_message = f"P{pid} has nothing to release."
        else:
            msg = f"P{pid} released everything it held or was waiting for."
            if granted:
                msg += " Now granted to " + ", ".join(f"P{g}" for g in granted) + "."
            self.dl_message = msg

    def clear_graph(self):
        self.deadlock.reset()
        self.dl_message = "Graph cleared."

    # --- Input --------------------------------------------------------------
    def handle(self, key):
        # Clicking anywhere other than the value being edited saves it
        if self.editing is not None and key != "cell_%d_%s" % self.editing:
            self.commit_edit()
        if key is None:
            return
        if key == "algo_fcfs":
            self.set_algo("FCFS")
        elif key == "algo_rr":
            self.set_algo("RR")
        elif key == "q_minus":
            self.change_quantum(-1)
        elif key == "q_plus":
            self.change_quantum(+1)
        elif key == "run":
            self.toggle_run()
        elif key == "step":
            self.step()
        elif key == "reset":
            self.reset_run()
        elif key == "theme":
            apply_theme("dark" if theme_name == "light" else "light")
        elif key == "add_proc":
            self.add_process()
        elif key == "defaults":
            self.restore_defaults()
        elif key.startswith("cell_"):
            _, row, field = key.split("_")
            self.start_edit(int(row), field)
        elif key.startswith("del_"):
            self.remove_process(int(key.split("_")[1]))
        elif key == "dl_clear":
            self.clear_graph()
        elif key.startswith("req_"):
            _, pid, rid = key.split("_")
            self.request(int(pid), int(rid))
        elif key.startswith("rel_"):
            self.release(int(key.split("_")[1]))


# =============================================================================
# Panels
# =============================================================================
def draw_header(app, ui):
    pygame.draw.rect(screen, SURFACE, (0, 0, SCREEN_WIDTH, 56))
    pygame.draw.line(screen, BORDER, (0, 56), (SCREEN_WIDTH, 56))
    text("OS Concepts Visualizer", F_TITLE, TEXT, 24, 28, "midleft")

    theme_btn = ui.button("theme", (SCREEN_WIDTH - 24 - 108, 12, 108, 32),
                          "Dark theme" if theme_name == "light" else "Light theme", font=F_SMALL)
    sched = app.scheduler
    algo = "FCFS" if app.algo == "FCFS" else f"Round Robin (q = {app.quantum})"
    if sched is None:
        status = "Ready"
    elif app.done:
        status = "Complete"
    elif app.paused:
        status = "Paused"
    else:
        status = "Running"
    t = sched.current_time if sched else 0
    right = text(f"t = {t}", F_H2, TEXT, theme_btn.left - 28, 28, "midright")
    text(f"{algo}  ·  {status}", F_BODY, MUTED, right.left - 28, 28, "midright")


def draw_chip(p, x, y, w=84, h=56, faded=False, sub=None):
    if faded:
        fill, fg, sub_fg = blend(p.color, SURFACE, 0.8), TEXT, MUTED
    else:
        fill, fg, sub_fg = p.color, ON_COLOR, blend(p.color, ON_COLOR, 0.8)
    pygame.draw.rect(screen, fill, (x, y, w, h), border_radius=8)
    text(f"P{p.pid}", F_CHIP, fg, x + 10, y + 8)
    if w >= 70:
        text(sub if sub is not None else f"{p.remaining_time} of {p.burst_time} left",
             F_CHIP_SUB, sub_fg, x + 10, y + h - 22)


def draw_cpu_panel(app, ui, x, y, w, h):
    card(x, y, w, h, "CPU scheduling", "One step is one time unit.")
    pad = x + 20
    inner_w = w - 40

    # Controls
    cy = y + 72
    ui.button("algo_fcfs", (pad, cy, 74, 34), "FCFS", selected=app.algo == "FCFS")
    ui.button("algo_rr", (pad + 80, cy, 116, 34), "Round Robin", selected=app.algo == "RR")
    qx = pad + 200
    q_enabled = app.algo == "RR"
    text("Quantum", F_SMALL, MUTED if q_enabled else FAINT, qx, cy + 17, "midleft")
    ui.button("q_minus", (qx + 58, cy + 3, 28, 28), "−",
              enabled=q_enabled and app.quantum > QUANTUM_RANGE[0])
    text(app.quantum, F_BODY_B, TEXT if q_enabled else FAINT, qx + 97, cy + 17, "center")
    ui.button("q_plus", (qx + 108, cy + 3, 28, 28), "+",
              enabled=q_enabled and app.quantum < QUANTUM_RANGE[1])
    if app.scheduler is None or app.done:
        run_label = "Run"
    else:
        run_label = "Resume" if app.paused else "Pause"
    bx = x + w - 20
    ui.button("reset", (bx - 70, cy, 70, 34), "Reset", enabled=app.scheduler is not None)
    ui.button("step", (bx - 146, cy, 70, 34), "Step", enabled=not app.done)
    ui.button("run", (bx - 232, cy, 80, 34), run_label, kind="primary", enabled=not app.done)

    sched = app.scheduler
    procs = sorted(sched.all_processes if sched else app.make_processes(), key=lambda p: p.pid)
    n = len(procs)

    # Running / ready queue
    ry = y + 132
    section_label("Running", pad, ry)
    if sched and sched.running_process:
        draw_chip(sched.running_process, pad, ry + 22)
    else:
        pygame.draw.rect(screen, DIVIDER, (pad, ry + 22, 84, 56), 1, border_radius=8)
        if sched and sched.ready_queue and not app.done:
            # Between time units: the next process is dispatched at the start of the next one
            text("next", F_SMALL, FAINT, pad + 42, ry + 40, "center")
            text(f"P{sched.ready_queue[0].pid}", F_BODY_B, MUTED, pad + 42, ry + 60, "center")
        else:
            text("idle", F_SMALL, FAINT, pad + 42, ry + 50, "center")

    qx0 = pad + 120
    section_label("Ready queue", qx0, ry)
    queue = list(sched.ready_queue) if sched else []
    max_chips = max(1, (x + w - 20 - qx0 + 10) // 94)
    shown = queue if len(queue) <= max_chips else queue[:max_chips - 1]
    for i, p in enumerate(shown):
        draw_chip(p, qx0 + i * 94, ry + 22)
    if len(shown) < len(queue):
        text(f"+{len(queue) - len(shown)} more", F_BODY_B, MUTED, qx0 + len(shown) * 94 + 4, ry + 50, "midleft")
    if not queue:
        text("empty", F_SMALL, FAINT, qx0, ry + 42)

    # Completed (chips shrink to fit up to MAX_PROCESSES)
    cy2 = ry + 100
    section_label("Completed", pad, cy2)
    done = sched.terminated_processes if sched else []
    chip_w = min(84, (inner_w + 10) // max(n, 1) - 10)
    for i, p in enumerate(done):
        draw_chip(p, pad + i * (chip_w + 10), cy2 + 22, w=chip_w, faded=True,
                  sub=f"done at {p.arrival_time + p.turnaround_time}")
    if not done:
        text("none yet", F_SMALL, FAINT, pad, cy2 + 42)
    waiting_mem = sched.waiting_for_admission() if sched else []
    if waiting_mem:
        text("Waiting for memory: " + ", ".join(f"P{p.pid}" for p in waiting_mem),
             F_SMALL, DANGER, x + w - 20, cy2, "topright")

    # Gantt chart
    gy = cy2 + 100
    section_label("Gantt chart", pad, gy)
    bar_y, bar_h = gy + 22, 32
    total = max(sched.current_time if sched else 0, 1)
    pygame.draw.rect(screen, FREE_FILL, (pad, bar_y, inner_w, bar_h))
    pygame.draw.rect(screen, DIVIDER, (pad, bar_y, inner_w, bar_h), 1)
    last_label_x = -100
    if sched and sched.gantt_chart:
        for label, start, end in sched.gantt_chart:
            x0 = pad + start / total * inner_w
            x1 = pad + end / total * inner_w
            rect = pygame.Rect(round(x0), bar_y, max(1, round(x1) - round(x0)), bar_h)
            if label == "IDLE":
                pygame.draw.rect(screen, IDLE_FILL, rect)
                name, fg = "idle", MUTED
            else:
                pygame.draw.rect(screen, color_for_pid(label), rect)
                name, fg = f"P{label}", ON_COLOR
            if rect.left > pad:
                pygame.draw.line(screen, SURFACE, (rect.left, bar_y), (rect.left, bar_y + bar_h - 1), 2)
            if rect.width >= 32:
                text(name, F_BODY_B, fg, rect.centerx, rect.centery, "center")
            if x0 - last_label_x >= 22:
                text(start, F_SMALL, MUTED, x0, bar_y + bar_h + 3, "midtop")
                last_label_x = x0
        end_x = pad + inner_w
        if end_x - last_label_x >= 22:
            text(sched.current_time, F_SMALL, MUTED, end_x, bar_y + bar_h + 3, "midtop")
    else:
        text("Press Run or Step to start.", F_SMALL, FAINT, pad + 12, bar_y + bar_h / 2, "midleft")

    # Process table (editable before a run)
    ty = bar_y + bar_h + 36
    section_label("Processes", pad, ty)
    if app.can_edit:
        ui.button("defaults", (x + w - 20 - 76, ty - 8, 76, 28), "Defaults", font=F_SMALL)
        ui.button("add_proc", (x + w - 20 - 76 - 104, ty - 8, 98, 28), "Add process",
                  enabled=len(app.rows) < MAX_PROCESSES, font=F_SMALL)
        hint = app.notice or "Click a value to change it."
    else:
        hint = app.notice or "Reset to edit processes."
    text(hint, F_SMALL, DANGER if app.notice else FAINT, pad + 92, ty - 1)

    cols = {"arrival": 150, "burst": 225, "memory": 315,
            "finish": 395, "waiting": 480, "turnaround": inner_w}
    head_y = ty + 26
    text("Process", F_SMALL, MUTED, pad, head_y)
    for name, dx in cols.items():
        label = "Memory KB" if name == "memory" else name.capitalize()
        text(label, F_SMALL, MUTED, pad + dx, head_y, "topright")
    pygame.draw.line(screen, DIVIDER, (pad, head_y + 21), (pad + inner_w, head_y + 21))

    row_h = 27
    row_y = head_y + 27
    for i, p in enumerate(procs):
        finished = p.state == "TERMINATED"
        pygame.draw.rect(screen, p.color, (pad, row_y + 6, 10, 10), border_radius=2)
        text(f"P{p.pid}", F_BODY, TEXT, pad + 18, row_y)
        if app.can_edit and len(app.rows) > 1:
            del_rect = pygame.Rect(pad + 48, row_y + 1, 22, 22)
            ui.region(f"del_{i}", del_rect)
            text("×", F_BODY_B, DANGER if ui.hovered(del_rect) else FAINT,
                 del_rect.centerx, del_rect.centery, "center")
        values = {"arrival": p.arrival_time, "burst": p.burst_time, "memory": p.memory_required}
        for field, value in values.items():
            right = pad + cols[field]
            cell = pygame.Rect(right - 62, row_y - 2, 68, row_h - 2)
            if app.editing == (i, field):
                pygame.draw.rect(screen, FIELD, cell, border_radius=4)
                pygame.draw.rect(screen, FOCUS, cell, 2, border_radius=4)
                shown_val = app.edit_buffer
                tr = text(shown_val, F_BODY, TEXT, right, row_y, "topright")
                caret_x = tr.right + 2 if shown_val else right - 1
                if pygame.time.get_ticks() // 500 % 2 == 0:
                    pygame.draw.line(screen, TEXT, (caret_x, row_y + 3), (caret_x, row_y + 19), 1)
                if not shown_val:
                    text(value, F_BODY, FAINT, right - 6, row_y, "topright")
                ui.region(f"cell_{i}_{field}", cell)
            elif app.can_edit:
                hover = ui.hovered(cell)
                if hover:
                    pygame.draw.rect(screen, HOVER, cell, border_radius=4)
                pygame.draw.line(screen, BORDER if not hover else MUTED,
                                 (cell.left + 8, cell.bottom - 2), (cell.right - 2, cell.bottom - 2))
                text(value, F_BODY, TEXT, right, row_y, "topright")
                ui.region(f"cell_{i}_{field}", cell)
            else:
                text(value, F_BODY, TEXT, right, row_y, "topright")
        for field, value in (("finish", p.arrival_time + p.turnaround_time),
                             ("waiting", p.waiting_time), ("turnaround", p.turnaround_time)):
            text(value if finished else "–", F_BODY, TEXT if finished else FAINT,
                 pad + cols[field], row_y, "topright")
        row_y += row_h
    for pid in app.rejected:
        text(f"P{pid} needs more memory than exists and was not scheduled.", F_SMALL, DANGER, pad, row_y)
        row_y += 22
    pygame.draw.line(screen, DIVIDER, (pad, row_y + 1), (pad + inner_w, row_y + 1))
    row_y += 8
    if done:
        avg_w = sum(p.waiting_time for p in done) / len(done)
        avg_t = sum(p.turnaround_time for p in done) / len(done)
        text("Average" if app.done else f"Average of {len(done)} finished", F_BODY_B, TEXT, pad, row_y)
        text(f"{avg_w:.2f}", F_BODY_B, TEXT, pad + cols["waiting"], row_y, "topright")
        text(f"{avg_t:.2f}", F_BODY_B, TEXT, pad + cols["turnaround"], row_y, "topright")
        busy = sum(e - s for l, s, e in sched.gantt_chart if l != "IDLE")
        text(f"CPU utilisation {100 * busy / sched.current_time:.0f}%", F_SMALL, MUTED,
             pad, row_y + 28)


def draw_memory_panel(app, x, y, w, h):
    mm = app.memory
    card(x, y, w, h, "Memory", f"First-fit, {mm.total_memory} KB")
    bar_x, bar_y, bar_w, bar_h = x + 84, y + 92, w - 124, h - 320
    pygame.draw.rect(screen, FREE_FILL, (bar_x, bar_y, bar_w, bar_h))
    text("Address", F_SMALL, FAINT, bar_x - 12, bar_y - 22, "topright")
    last_label_y = -100
    for start, size, pid in mm.blocks:
        y0 = bar_y + start / mm.total_memory * bar_h
        y1 = bar_y + (start + size) / mm.total_memory * bar_h
        rect = pygame.Rect(bar_x, round(y0), bar_w, max(1, round(y1) - round(y0)))
        if pid is None:
            fg, label = FAINT, f"free  {size} KB"
        else:
            pygame.draw.rect(screen, color_for_pid(pid), rect)
            fg, label = ON_COLOR, f"P{pid}  {size} KB"
        if rect.top > bar_y:
            pygame.draw.line(screen, BORDER if pid is None else SURFACE,
                             (bar_x, rect.top), (bar_x + bar_w - 1, rect.top), 2)
        if rect.height >= 22:
            text(label, F_SMALL, fg, rect.centerx, rect.centery, "center")
        if y0 - last_label_y >= 18:
            text(start, F_SMALL, MUTED, bar_x - 12, y0, "midright")
            last_label_y = y0
    if bar_y + bar_h - last_label_y >= 18:
        text(mm.total_memory, F_SMALL, MUTED, bar_x - 12, bar_y + bar_h, "midright")
    pygame.draw.rect(screen, BORDER, (bar_x, bar_y, bar_w, bar_h), 1)

    holes = [size for _, size, pid in mm.blocks if pid is None]
    stats = [("Used", f"{mm.used_memory()} KB"),
             ("Free", f"{sum(holes)} KB"),
             ("Free holes", str(len(holes))),
             ("Largest hole", f"{max(holes) if holes else 0} KB")]
    sy = bar_y + bar_h + 28
    for label, value in stats:
        text(label, F_BODY, MUTED, x + 20, sy)
        text(value, F_BODY_B, TEXT, x + w - 20, sy, "topright")
        sy += 28
    if app.done:
        lines = ["Every process has finished, so all", "memory has been released."]
    else:
        lines = ["A process gets memory when it arrives", "and releases it when it finishes."]
    text(lines[0], F_SMALL, FAINT, x + 20, y + h - 54)
    text(lines[1], F_SMALL, FAINT, x + 20, y + h - 36)


def draw_deadlock_panel(app, ui, x, y, w, h):
    dm = app.deadlock
    dm.detect_deadlock()
    dead = set(dm.deadlocked_pids)
    card(x, y, w, h, "Deadlock detection", "Resource allocation graph, one instance per resource")

    # Graph: processes on the left, resources on the right
    radius = 28
    gx0, gx1 = x + 120, x + w - 120
    gy0, spacing = y + 116, 104
    p_pos = {pid: (gx0, gy0 + i * spacing) for i, pid in enumerate(DL_PROCESSES)}
    span = (len(DL_PROCESSES) - 1) * spacing
    r_pos = {rid: (gx1, gy0 + (rid * span / (DL_RESOURCES - 1) if DL_RESOURCES > 1 else span / 2))
             for rid in range(DL_RESOURCES)}

    def edge_points(a, b):
        ang = math.atan2(b[1] - a[1], b[0] - a[0])
        return ((a[0] + radius * math.cos(ang), a[1] + radius * math.sin(ang)),
                (b[0] - (radius + 3) * math.cos(ang), b[1] - (radius + 3) * math.sin(ang)))

    for rid, data in dm.resources.items():
        if data["held_by"] in p_pos:
            s, e = edge_points(r_pos[rid], p_pos[data["held_by"]])
            arrow(DANGER if data["held_by"] in dead else TEXT, s, e)
        for pid in data["requests"]:
            if pid in p_pos:
                s, e = edge_points(p_pos[pid], r_pos[rid])
                arrow(DANGER if pid in dead else MUTED, s, e, dashed=True)

    for pid, (px, py) in p_pos.items():
        is_dead = pid in dead
        pygame.draw.circle(screen, DANGER_BG if is_dead else SURFACE, (px, py), radius)
        pygame.draw.circle(screen, DANGER if is_dead else TEXT, (px, py), radius, 2)
        text(f"P{pid}", F_BODY_B, DANGER if is_dead else TEXT, px, py, "center")
    for rid, (rx, ry) in r_pos.items():
        rect = pygame.Rect(rx - radius, ry - radius, radius * 2, radius * 2)
        involved = dm.resources[rid]["held_by"] in dead
        pygame.draw.rect(screen, DANGER_BG if involved else SURFACE, rect, border_radius=4)
        pygame.draw.rect(screen, DANGER if involved else TEXT, rect, 2, border_radius=4)
        text(f"R{rid}", F_BODY_B, DANGER if involved else TEXT, rx, ry, "center")

    # Legend
    ly = gy0 + span + 58
    arrow(TEXT, (x + 20, ly + 9), (x + 58, ly + 9))
    text("holds", F_SMALL, MUTED, x + 66, ly)
    arrow(MUTED, (x + 130, ly + 9), (x + 168, ly + 9), dashed=True)
    text("waits for", F_SMALL, MUTED, x + 176, ly)

    # Status
    banner = pygame.Rect(x + 20, ly + 34, w - 40, 58)
    if dead:
        pygame.draw.rect(screen, DANGER_BG, banner, border_radius=8)
        names = ", ".join(f"P{p}" for p in sorted(dead))
        text(f"Deadlock: {names} can never proceed", F_BODY_B, DANGER, banner.x + 14, banner.y + 9)
    else:
        pygame.draw.rect(screen, OK_BG, banner, border_radius=8)
        text("No deadlock", F_BODY_B, OK, banner.x + 14, banner.y + 9)
    text(app.dl_message, F_SMALL, MUTED, banner.x + 14, banner.y + 33)

    # Actions: one row per process
    ay = banner.bottom + 26
    section_label("Actions", x + 20, ay)
    ui.button("dl_clear", (x + w - 20 - 110, ay - 8, 110, 30), "Clear graph")
    for i, pid in enumerate(DL_PROCESSES):
        row_y = ay + 30 + i * 42
        text(f"P{pid}", F_BODY_B, TEXT, x + 20, row_y + 17, "midleft")
        bx = x + 64
        for rid in range(DL_RESOURCES):
            ui.button(f"req_{pid}_{rid}", (bx, row_y, 130, 34), f"Request R{rid}")
            bx += 138
        ui.button(f"rel_{pid}", (bx, row_y, 120, 34), "Release all")


def draw_footer():
    text("Space  run / pause        →  step        R  reset        T  theme", F_SMALL, FAINT,
         SCREEN_WIDTH / 2, SCREEN_HEIGHT - 16, "center")


# =============================================================================
# Main loop
# =============================================================================
KEYMAP = {pygame.K_SPACE: "run", pygame.K_RIGHT: "step", pygame.K_r: "reset", pygame.K_t: "theme"}


def main():
    app = App()
    ui = UI()
    while True:
        dt = clock.tick(60) or 0
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                pygame.quit()
                sys.exit()
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                app.handle(ui.hit(to_canvas(event.pos)))
            elif event.type == pygame.KEYDOWN:
                if app.editing is not None:
                    app.edit_key(event)   # shortcuts are off while typing a value
                elif event.key in KEYMAP:
                    key = KEYMAP[event.key]
                    if key in ("run", "step") and app.done:
                        continue
                    if key == "reset" and app.scheduler is None:
                        continue
                    app.handle(key)

        app.update(dt)

        mouse = to_canvas(pygame.mouse.get_pos()) if pygame.mouse.get_focused() else (-1, -1)
        ui.begin_frame(mouse)
        screen.fill(BG)
        draw_header(app, ui)
        top, height = 72, SCREEN_HEIGHT - 72 - 36
        draw_cpu_panel(app, ui, 20, top, 620, height)
        draw_memory_panel(app, 656, top, 320, height)
        draw_deadlock_panel(app, ui, 992, top, SCREEN_WIDTH - 992 - 20, height)
        draw_footer()
        present()


if __name__ == "__main__":
    main()
