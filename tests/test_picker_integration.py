"""Integration test for baseline tests: stopping the picker stops the test runner it started.

Intent: the accepted plan's part 10 - a cancelled gate run must not leave a test runner behind in the
working copy the gate then removes.
"""
import os
import signal
import subprocess
import sys

from tests.fixtures import BASELINE
from tests.test_picker import PYTHON, PYTHON_PICKER, Picker

# Windows has no SIGHUP, and SIGINT reaches only the picker's own console. The two stops a Windows run gets are SIGTERM,
# which Python sends as TerminateProcess (how a cancelled run kills the picker), and Ctrl+Break to the picker's own
# process group. Only the SIGTERM round checks the picker's job object: Ctrl+Break reaches the runner in the same
# group too, so that round shows only that no runner outlives it.
STOPS = ([signal.SIGTERM, signal.CTRL_BREAK_EVENT] if os.name == "nt"
         else [signal.SIGTERM, signal.SIGHUP, signal.SIGINT])
GROUP = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0


class Stopped(Picker):
    def test_stopping_the_picker_stops_the_test_runner(self):
        # The slow test prints its process id on the picker's output, then waits as a long suite does.
        slow = ("import os\nimport time\nimport unittest\nfrom app import calc\n\n\nclass Slow(unittest.TestCase):\n"
                "    def test_slow(self):\n        print('runner', os.getpid(), flush=True)\n"
                "        time.sleep(60)\n")  # baseline:allow-test-sleep: the long suite the signal stops
        work = self.project({**PYTHON, "tests/test_slow.py": slow}, PYTHON_PICKER)
        self.change(work, {"app/calc.py": "def add(a, b):\n    return b + a\n"})
        for number in STOPS:
            with self.subTest(signal=number.name):
                picker = subprocess.Popen([sys.executable, "-I", "-B", str(BASELINE), "tests"], cwd=work, text=True,
                                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                          creationflags=GROUP)
                line = ""
                while not line.startswith("runner "):
                    line = picker.stdout.readline()
                    self.assertNotEqual(line, "", "the picker ended before the slow test started")
                picker.send_signal(number)
                # The runner holds the pipe's write end, so the read ends only once the runner is gone too.
                picker.communicate(timeout=10)
                self.assertNotEqual(picker.returncode, 0)
