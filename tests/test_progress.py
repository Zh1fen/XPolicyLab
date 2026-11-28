"""Progress counts are live observations, separate from reconciled results."""

import unittest
from unittest.mock import patch

from XPolicyLab.evaluation.progress import LIBERO_EPISODE, Progress


class ProgressTests(unittest.TestCase):
    def test_libero_split_log_counts_carry_across_suites(self):
        updates = []
        progress = Progress(updates.append, 4, "episode")
        first = progress.log_counter(LIBERO_EPISODE, 0, 2)
        first(b"INFO:root:Starting episode 1...\nINFO:root:# episodes completed")
        self.assertEqual(updates[-1]["completed"], 0)
        first(b" so far: 1\n\rINFO:root:# episodes completed so far: 2\n")
        self.assertEqual(updates[-1]["completed"], 2)
        progress.reset_rate()
        second = progress.log_counter(LIBERO_EPISODE, 2, 2)
        second(b"INFO:root:# episodes completed so far: 3\n")
        self.assertEqual(updates[-1]["completed"], 2)
        second(b"INFO:root:# episodes completed so far: 1\n")
        self.assertEqual(updates[-1]["completed"], 3)
        self.assertIsNone(updates[-1]["eta_seconds"])

    def test_eta_uses_completion_samples_and_resets_for_new_suite(self):
        updates = []
        progress = Progress(updates.append, 10, "episode")
        with patch("XPolicyLab.evaluation.progress.time.monotonic", side_effect=[100.0, 104.0, 108.0]):
            progress.advance(1)
            progress.advance(2)
            self.assertIsNone(updates[-1]["eta_seconds"])
            progress.advance(3)
        self.assertEqual(updates[-1]["eta_seconds"], 28)
        progress.reset_rate()
        self.assertEqual(updates[-1]["completed"], 3)
        self.assertIsNone(updates[-1]["eta_seconds"])
