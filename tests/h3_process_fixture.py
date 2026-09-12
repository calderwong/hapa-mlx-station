"""A non-orchestrating child used only by bounded process-cleanup tests."""
import os
from pathlib import Path
import signal
import sys
import time

assert os.environ.get("HAPA_H3_ROLE") == "backend"
assert "NODE_OPTIONS" not in os.environ and "PYTHONPATH" not in os.environ and "VPIPE_PLUGINS" not in os.environ
Path(sys.argv[1]).write_text(str(os.getpid()))
if "--stubborn" in sys.argv:
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
while True:
    time.sleep(0.05)
