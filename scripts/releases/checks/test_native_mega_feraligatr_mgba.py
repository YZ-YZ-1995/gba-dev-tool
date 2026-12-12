"""Real Mega menu confirmation and field return in an isolated mGBA session."""

from pathlib import Path
import struct

STATE=Path(__file__).resolve().parents[3] / 'artifacts/emulator/geometry-night-warp-1/after.state'
PARTY,MONS,INPUT,MAIN=0x020244EC,0x02024084,0x02023064,0x03005D04


def halfword(session,address):return int.from_bytes(session.read(address,2),'little')


def snapshot(session):
    mega=session.word(0x0203F014)
    return {'frame':session.frame,'input':session.read(INPUT,1)[0],
            'main':session.word(MAIN),'stats':list(struct.unpack('<6H',session.read(MONS,12))),
            'types':list(session.read(MONS+33,2)),'ability':halfword(session,0x0203F000),
            'mega':session.read(mega,3).hex() if 0x02000000<=mega<0x02040000 else None,
            'party_species':halfword(session,PARTY+32),'item':halfword(session,PARTY+34),
            'party_stats':list(struct.unpack('<5H',session.read(PARTY+90,10))),
            'hp':[halfword(session,MONS+40+88*i) for i in (0,1)]}


def pulse(session,key,wait=25):
    session.run(4,(key,));session.run(wait)


def choosing(session):
    return session.word(MAIN)==0x0803BE75 and session.read(INPUT,1)==b'\x12'
