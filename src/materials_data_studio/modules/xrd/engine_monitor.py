"""Read per-run refinement telemetry, without capturing paths or raw solver output."""

import json
import math
import re
import time
from collections import deque
from pathlib import Path

import numpy as np
import psutil


class EngineMonitor:
    def __init__(self, name, limit, progress, *, outer=False, refine=True):
        self.name = name
        self.limit = limit
        self.progress = progress
        self.outer = outer
        self.refine = refine
        self.history: deque[str] = deque(maxlen=500)
        self.started = self.last = self.heartbeat = time.monotonic()
        self.percent = -1 if outer else 0
        self.stage = "Starting"
        self.trial = 0
        self.cpu = None
        self.offset = 0
        self.previous = None
        self.cycle = 0
        self.pending = 0
        self.path: Path | None = None

    def attach(self, path: Path):
        self.path = path
        self.cpu = None
        self.offset = self.pending = self.cycle = 0
        self.previous = None

    def report(self, message, percent=None):
        self.last = time.monotonic()
        self.heartbeat = self.last
        self.stage = message
        if percent is not None and not self.outer:
            self.percent = max(self.percent, min(99, round(percent)))
        text = f"{self.name} · {message}"
        if self.outer:
            text += f" · Evaluation {self.trial}"
        self.history.append(f"{self.last - self.started:.1f}s  {text}")
        if self.progress:
            self.progress(self.percent, text)

    def iteration(self, stage, number, rwp):
        self.cycle = number
        label = f"{stage} {number}/{self.limit}"
        if rwp is not None and math.isfinite(rwp):
            # GSAS-II clips histogram wR to 100% in its plotting callback.
            capped = self.name == "GSAS-II" and rwp >= 100
            label += f" · Rwp {'≥' if capped else ''}{rwp:.5g}%"
            if self.previous is not None and not capped:
                label += f" · Δ {rwp - self.previous:+.3g} pp"
            self.previous = None if capped else rwp
        two_pass = self.name == "GSAS-II" and self.refine
        completed = number + (self.limit if stage == "Refinement" else 0)
        self.report(label, 100 * completed / (self.limit * (2 if two_pass else 1)))

    def _read(self, final):
        if self.path is None:
            return
        try:
            if self.path.stat().st_size <= self.offset:
                return
            with self.path.open("rb") as stream:
                stream.seek(self.offset)
                for raw in stream:
                    if not final and not raw.endswith(b"\n"):
                        break
                    self.offset += len(raw)
                    line = raw.decode("ascii", "replace")
                    if self.name == "FullProf":
                        if m := re.search(r">>>\s*CYCLE:\s*(\d+)", line):
                            self.pending = int(m[1])
                        elif self.pending and (m := re.search(r"\bRwp:\s*(\S+)", line)):
                            try:
                                value = float(m[1])
                            except ValueError:
                                value = None
                            self.iteration("Cycle", self.pending, value)
                            self.pending = 0
                    else:
                        try:
                            trial, stage, number, rwp = json.loads(line)
                        except (ValueError, TypeError):
                            continue
                        self.trial = trial
                        if number:
                            self.iteration(stage, number, rwp)
                        else:
                            self.previous = None
                            self.report(stage)
        except OSError:
            # Some Windows builds lock the log until the batch exits.
            return

    def poll(self, process=None):
        self._read(process is None)
        now = time.monotonic()
        if process is None or not self.progress or now - self.heartbeat < 3:
            return
        self.heartbeat = now
        activity = "Running"
        try:
            times = psutil.Process(process.pid).cpu_times()
            cpu = times.user + times.system
            if self.cpu is not None:
                activity = "CPU active" if cpu > self.cpu else "Waiting"
            self.cpu = cpu
        except (OSError, AttributeError, psutil.Error):
            pass
        silence = int(now - self.last)
        if silence >= 60:
            activity += " · No new solver progress"
        self.progress(self.percent, f"{self.name} · {activity} · Last update {silence}s ago · {self.stage}")

    def log(self):
        return "\n".join(self.history)


def correlations(names, covariance):
    """Report strong parameter correlations without changing the optimization."""
    if covariance is None or len(names) < 2:
        return []
    matrix = np.asarray(covariance, dtype=float)
    if matrix.shape != (len(names), len(names)):
        return []
    with np.errstate(invalid="ignore", divide="ignore"):
        sigma = np.sqrt(np.diag(matrix))
        coeff = matrix / np.outer(sigma, sigma)
    pairs = [(abs(coeff[i, j]), i, j) for i, j in zip(*np.triu_indices(len(names), 1), strict=True)
             if np.isfinite(coeff[i, j]) and abs(coeff[i, j]) >= .95]
    return [f"Strong correlation: {names[i]} / {names[j]} ({coeff[i, j]:+.2%})"
            for _, i, j in sorted(pairs, reverse=True)[:10]]
