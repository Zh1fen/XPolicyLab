"""Count completed evaluation work and estimate remaining time from observed throughput."""

from collections import deque
import re
import time

from .store import now


LIBERO_EPISODE = re.compile(rb"(?:^|:\s*)# episodes completed so far: (\d+)$")
PROTOCOL_EPISODE = re.compile(rb"^\[episode (\d+)/\d+\]")


class Progress:
    def __init__(self, publish, total, unit):
        self.publish = publish
        self.total = total
        self.unit = unit
        self.completed = 0
        self.samples = deque(maxlen=20)
        self.report()

    def report(self, elapsed_per_unit=None):
        eta = None
        if elapsed_per_unit is not None and self.completed < self.total:
            eta = round(elapsed_per_unit * (self.total - self.completed))
        self.publish(dict(completed=self.completed, total=self.total, unit=self.unit, eta_seconds=eta,
                          seconds_per_unit=elapsed_per_unit, sampled_at=now()))

    def reset_rate(self):
        self.samples.clear()
        self.report()

    def advance(self, completed):
        if not self.completed < completed <= self.total:
            return
        self.completed = completed
        self.samples.append((time.monotonic(), completed))
        duration = self.samples[-1][0] - self.samples[0][0]
        count = completed - self.samples[0][1]
        rate = duration / count if count >= 2 and duration >= 0.5 else None
        self.report(rate)

    def log_counter(self, pattern, base, limit):
        """Track the maximum count from complete log lines for one subprocess."""
        pending = b""

        def consume(data):
            nonlocal pending
            lines = (pending + data).split(b"\n")
            pending = lines.pop()[-65536:]
            completed = 0
            for line in lines:
                # tqdm writes carriage returns before some logging records.
                match = pattern.search(line.rstrip(b"\r").rsplit(b"\r", 1)[-1])
                if match:
                    count = int(match[1])
                    if count <= limit:
                        completed = max(completed, count)
            self.advance(base + completed)

        return consume
