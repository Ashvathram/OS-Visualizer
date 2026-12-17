# OS Simulation Backend Logic
# Shared by osvisualizer.py (pygame) and osvisualizer_streamlit.py (Streamlit).
from collections import deque

# Fixed, colour-blind-friendly palette so a process has the same colour everywhere.
PALETTE = [
    (78, 121, 167),   # blue
    (211, 114, 39),   # orange
    (75, 154, 71),    # green
    (156, 107, 152),  # purple
    (63, 143, 138),   # teal
    (154, 138, 46),   # olive
    (157, 117, 93),   # brown
    (101, 110, 130),  # slate
]


def color_for_pid(pid):
    return PALETTE[(int(pid) - 1) % len(PALETTE)]


def _require_int(name, value, minimum):
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} must be a whole number, got {value!r}")
    if value < minimum:
        raise ValueError(f"{name} must be at least {minimum}, got {value}")


class Process:
    def __init__(self, pid, arrival_time, burst_time, memory_required, priority=0):
        _require_int("PID", pid, 1)
        _require_int("Arrival time", arrival_time, 0)
        _require_int("Burst time", burst_time, 1)
        _require_int("Memory", memory_required, 1)
        self.pid = pid
        self.arrival_time = arrival_time
        self.burst_time = burst_time
        self.initial_burst_time = burst_time  # Store for display
        self.memory_required = memory_required
        self.priority = priority
        self.remaining_time = burst_time
        self.state = 'NEW'
        self.color = color_for_pid(pid)
        self.memory_block_id = -1
        self.resources_held = []
        self.turnaround_time = 0
        self.waiting_time = 0


# =============================================================================
# CPU Scheduling
# =============================================================================
# Time model: tick() simulates the interval [current_time, current_time + 1).
# A process dispatched at time t does one unit of work in that same tick, so a
# process with burst B occupies the CPU for exactly B units.

class Scheduler:
    def __init__(self, processes, on_terminate=None, admit=None):
        """on_terminate(process): called when a process finishes (e.g. free its memory).
        admit(process) -> bool: called when a process arrives; if it returns False the
        process waits (state stays NEW) and is retried every tick (e.g. no memory yet)."""
        pids = [p.pid for p in processes]
        if len(pids) != len(set(pids)):
            raise ValueError("Process IDs must be unique")
        self.original_processes = list(processes)  # Store for reset
        self.on_terminate = on_terminate
        self.admit = admit
        self.reset()

    def reset(self):
        for p in self.original_processes:
            p.remaining_time = p.burst_time
            p.state = 'NEW'
            p.memory_block_id = -1
            p.resources_held = []
            p.turnaround_time = 0
            p.waiting_time = 0
        self.all_processes = sorted(self.original_processes, key=lambda p: (p.arrival_time, p.pid))
        self.ready_queue = deque()
        self.running_process = None
        self.terminated_processes = []
        self.gantt_chart = []  # (pid or 'IDLE', start_time, end_time)
        self.current_time = 0
        # Processes arriving at t = 0 are in the ready queue straight away.
        # (If an admit callback is used, reset whatever it allocates first.)
        self._admit_arrivals()

    def is_done(self):
        return len(self.terminated_processes) == len(self.all_processes)

    def _admit_arrivals(self):
        for p in self.all_processes:
            if p.state == 'NEW' and p.arrival_time <= self.current_time:
                if self.admit is not None and not self.admit(p):
                    continue  # e.g. waiting for memory; retried next tick
                p.state = 'READY'
                self.ready_queue.append(p)

    def waiting_for_admission(self):
        """Processes that have arrived but were not admitted yet."""
        return [p for p in self.all_processes if p.state == 'NEW' and p.arrival_time < self.current_time]

    def _record(self, label):
        """Extend the last Gantt segment if it is the same label, else start a new one."""
        t = self.current_time
        if self.gantt_chart and self.gantt_chart[-1][0] == label and self.gantt_chart[-1][2] == t:
            _, start, _ = self.gantt_chart.pop()
            self.gantt_chart.append((label, start, t + 1))
        else:
            self.gantt_chart.append((label, t, t + 1))

    def _terminate(self, p):
        p.state = 'TERMINATED'
        p.remaining_time = 0
        p.turnaround_time = self.current_time + 1 - p.arrival_time
        p.waiting_time = p.turnaround_time - p.burst_time  # includes time spent waiting for admission
        self.terminated_processes.append(p)
        if self.on_terminate:
            self.on_terminate(p)

    def _dispatch(self):
        """Pick the next process from the ready queue (FCFS order by default)."""
        p = self.ready_queue.popleft()
        p.state = 'RUNNING'
        return p

    def _after_unit(self, p):
        """Hook run after the running process did one unit of work (and did not finish)."""

    def tick(self):
        """Advance one time unit. Returns True once every process has terminated."""
        if self.is_done():
            return True

        self._admit_arrivals()

        if self.running_process is None and self.ready_queue:
            self.running_process = self._dispatch()

        # Everyone still in the ready queue waits during this unit
        for p in self.ready_queue:
            p.waiting_time += 1

        p = self.running_process
        if p is not None:
            p.remaining_time -= 1
            self._record(p.pid)
            if p.remaining_time <= 0:
                self._terminate(p)
                self.running_process = None
            else:
                self._after_unit(p)
        else:
            self._record('IDLE')

        self.current_time += 1
        if not self.is_done():
            # Admit arrivals now, so the state shown "at time t" includes them
            self._admit_arrivals()
        return self.is_done()


class SchedulerFCFS(Scheduler):
    pass


class SchedulerRR(Scheduler):
    def __init__(self, processes, time_quantum, on_terminate=None, admit=None):
        _require_int("Time quantum", time_quantum, 1)
        self.time_quantum = time_quantum
        self.quantum_timer = 0
        self._preempted = None
        super().__init__(processes, on_terminate, admit)

    def reset(self):
        self.quantum_timer = 0
        self._preempted = None  # cleared first: super().reset() admits arrivals
        super().reset()

    def _admit_arrivals(self):
        # Convention: processes arriving at time t are queued *before* a process
        # preempted at time t.
        super()._admit_arrivals()
        if self._preempted is not None:
            self.ready_queue.append(self._preempted)
            self._preempted = None

    def _dispatch(self):
        self.quantum_timer = 0
        return super()._dispatch()

    def _after_unit(self, p):
        self.quantum_timer += 1
        if self.quantum_timer >= self.time_quantum:
            p.state = 'READY'
            self._preempted = p
            self.running_process = None


# =============================================================================
# Memory Management (First-Fit)
# =============================================================================

class MemoryManager:
    def __init__(self, total_memory):
        _require_int("Total memory", total_memory, 1)
        self.total_memory = total_memory
        self.blocks = [(0, total_memory, None)]  # (start_address, size, process_id)

    def reset(self):
        self.blocks = [(0, self.total_memory, None)]

    def allocate_first_fit(self, size, pid):
        """Returns the start address, or -1 if no free block is big enough
        (or the size is invalid, or pid already owns a block)."""
        if pid is None or size <= 0 or self.owns(pid):
            return -1
        for i, (start, block_size, p_id) in enumerate(self.blocks):
            if p_id is None and block_size >= size:
                self.blocks[i] = (start, size, pid)
                if block_size > size:
                    self.blocks.insert(i + 1, (start + size, block_size - size, None))
                return start
        return -1

    def owns(self, pid):
        return any(p == pid for _, _, p in self.blocks)

    def free(self, pid):
        """Frees every block owned by pid. Returns True if anything was freed."""
        if pid is None:
            return False
        freed = False
        for i, (start, size, p_id) in enumerate(self.blocks):
            if p_id == pid:
                self.blocks[i] = (start, size, None)
                freed = True
        # Coalesce adjacent free blocks
        i = 0
        while i < len(self.blocks) - 1:
            start1, size1, pid1 = self.blocks[i]
            _, size2, pid2 = self.blocks[i + 1]
            if pid1 is None and pid2 is None:
                self.blocks.pop(i + 1)
                self.blocks[i] = (start1, size1 + size2, None)
            else:
                i += 1
        return freed

    def used_memory(self):
        return sum(size for _, size, pid in self.blocks if pid is not None)


# =============================================================================
# Deadlock Detection (single-instance resources)
# =============================================================================

class DeadlockManager:
    def __init__(self, num_resources):
        _require_int("Number of resources", num_resources, 1)
        self.num_resources = num_resources
        self.reset()

    def reset(self):
        self.resources = {i: {'held_by': None, 'requests': []} for i in range(self.num_resources)}
        self.deadlocked_pids = []

    def request(self, pid, rid):
        """Returns True if granted (or already held), False if pid must wait."""
        if rid not in self.resources:
            raise ValueError(f"No resource R{rid} (valid: R0-R{self.num_resources - 1})")
        data = self.resources[rid]
        if data['held_by'] is None:
            data['held_by'] = pid
            return True
        if data['held_by'] == pid:
            return True  # Already holds it; don't make a process wait on itself
        if pid not in data['requests']:
            data['requests'].append(pid)
        return False

    def release(self, pid):
        """Releases everything pid holds and drops its pending requests.
        Returns the pids that were granted a resource as a result."""
        unblocked_pids = []
        for data in self.resources.values():
            if pid in data['requests']:
                data['requests'].remove(pid)
            if data['held_by'] == pid:
                data['held_by'] = None
                if data['requests']:
                    new_pid = data['requests'].pop(0)
                    data['held_by'] = new_pid
                    unblocked_pids.append(new_pid)
        return unblocked_pids

    def detect_deadlock(self, processes=None):
        """Detection by graph reduction: repeatedly let any process finish whose
        requested resources are free or held by a process that can finish.
        Whatever cannot finish is deadlocked (on a cycle, or waiting on one).

        processes: optional list of Process objects; TERMINATED ones are ignored.
        If omitted, every pid that holds or requests a resource is considered."""
        involved = set()
        for data in self.resources.values():
            if data['held_by'] is not None:
                involved.add(data['held_by'])
            involved.update(data['requests'])
        if processes is not None:
            terminated = {p.pid for p in processes if getattr(p, 'state', None) == 'TERMINATED'}
            involved -= terminated

        waiting_on = {pid: [] for pid in involved}  # pid -> holders it waits for
        for data in self.resources.values():
            holder = data['held_by']
            for req_pid in data['requests']:
                if req_pid in waiting_on and holder is not None and holder in involved:
                    waiting_on[req_pid].append(holder)

        can_finish = set()
        changed = True
        while changed:
            changed = False
            for pid in involved - can_finish:
                if all(h in can_finish for h in waiting_on[pid]):
                    can_finish.add(pid)
                    changed = True

        self.deadlocked_pids = sorted(involved - can_finish)
        return bool(self.deadlocked_pids)
