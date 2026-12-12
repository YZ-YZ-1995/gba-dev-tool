"""Create a new next81 save from an explicit roster; never write the source save."""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import research_ue56_save_stream as native


def open_save(payload):
    assert len(payload) == 0x20010
    machine = native.Experiment({i:payload[i*4096:(i+1)*4096] for i in range(32)})
    assert machine.call(0x152DD0, 0xFFFF, native.RAM_LOCATIONS) == 1
    return machine


def get(m, addr, field):
    return m.call(0x6A674, addr, field, 0)
