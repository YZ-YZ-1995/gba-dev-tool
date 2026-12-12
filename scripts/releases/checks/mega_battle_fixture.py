"""Prepare the native Mega selection state with an explicit ROM payload."""

import struct
from types import SimpleNamespace

from gba_tool import native_champions_mega as feature
import test_native_revival_blessing as battle
import test_native_zero_to_hero as hero
from test_native_revival_blessing import call, put


KEY_STONE = 120


def mega_cpu(payload, species, item, *, key=True, level=50):
    cpu = battle.NativeRevivalBlessingTests.cpu(SimpleNamespace(payload=payload),flags=8)
    mon = hero.record(cpu,species,0,level=level,mint=17,hyper=0x15)
    hero.record(cpu,25,1)
    put(cpu,mon+34,item,'<H')
    hero.refresh_battle_mon(cpu,mon,0,0)
    put(cpu,feature.MONS+0x2E,item,'<H')
    put(cpu,0x03005D90,0x02033100)  # Isolated SaveBlock2 with a zero encryption key.
    pocket = call(cpu,0x080D7590,KEY_STONE)-1
    put(cpu,0x02039DD8+8*pocket,0x02033200)
    put(cpu,0x02039DDC+8*pocket,1,'<B')
    cpu.mem_write(0x02033200,struct.pack('<2H',KEY_STONE if key else 0,int(key)))
    hero.set_commands(cpu,b'\x3D')
    return cpu,mon
