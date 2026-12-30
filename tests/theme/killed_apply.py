"""Helper for test_transaction: apply (or roll back) and die at a chosen step."""
import os
import signal
import sys
from pathlib import Path

from support import FakeSystem, Sandbox

from engine import ini, transaction


def die(*args):
    os.kill(os.getpid(), signal.SIGKILL)


tmp, step = Path(sys.argv[1]), sys.argv[2]
case = Sandbox()
case.home, case.source = tmp / "home", tmp / "source"
case.paths, case.system = case.detect(), FakeSystem(tmp / "gsettings.json")
if step == "links":
    transaction.link_atomic = die
elif step == "select":
    transaction.Store.select = die
elif step == "ini":
    ini.put = die
elif step == "config":
    write = transaction.write_atomic
    transaction.write_atomic = lambda path, text: die() if path.name == "config.toml" else write(path, text)
elif step in ("gsettings", "rollback"):
    case.system.gsettings_set = die
case.rollback() if step == "rollback" else case.apply("dracula")
sys.exit("was not killed")
