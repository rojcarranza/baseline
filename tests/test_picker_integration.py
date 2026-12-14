"""Integration test for baseline tests: stopping the picker stops the test runner it started.

Intent: the accepted plan's part 10 - a cancelled gate run must not leave a test runner behind in the
working copy the gate then removes.
"""
import os
import signal
import subprocess
import sys
import unittest

from tests.fixtures import BASELINE
from tests.test_picker import PYTHON, PYTHON_PICKER, Picker


# Windows delivers no SIGTERM, SIGHUP or SIGINT to another process, so what this test sends cannot be sent there;
# a cancelled run on Windows ends its processes through the budget instead.
@unittest.skipIf(os.name == "nt", "Windows has no signals to send to a running picker")
class Stopped(Picker):
    def test_stopping_the_picker_stops_the_test_runner(self):
        # The slow test prints its process id on the picker's output, then waits as a long suite does.
        slow = ("import os\nimport time\nimport unittest\nfrom app import calc\n\n\nclass Slow(unittest.TestCase):\n"
                "    def test_slow(self):\n        print('runner', os.getpid(), flush=True)\n"
                "        time.sleep(60)\n")  # baseline:allow-test-sleep: the long suite the signal stops
        work = self.project({**PYTHON, "tests/test_slow.py": slow}, PYTHON_PICKER)
        self.change(work, {"app/calc.py": "def add(a, b):\n    return b + a\n"})
        for number in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
            with self.subTest(signal=number.name):
                picker = subprocess.Popen([sys.executable, "-I", "-B", str(BASELINE), "tests"], cwd=work, text=True,
                                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
                line = ""
                while not line.startswith("runner "):
                    line = picker.stdout.readline()
                    self.assertNotEqual(line, "", "the picker ended before the slow test started")
                picker.send_signal(number)
                # The runner holds the pipe's write end, so the read ends only once the runner is gone too.
                picker.communicate(timeout=10)
                self.assertNotEqual(picker.returncode, 0)
