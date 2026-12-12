"""Real Mega Greninja confirmation and two different native moves in mGBA."""

from test_native_mega_feraligatr_mgba import snapshot, pulse, choosing, INPUT


def observe(session):
    result=snapshot(session)
    battle=session.word(0x02024218)
    result['protean_flags']=session.read(battle+0x14E,1)[0]
    result['move']=int.from_bytes(session.read(0x020241EA,2),'little')
    result['attacker']=session.read(0x0202420B,1)[0]
    return result


def wait_for_action(session,limit=6000):
    for tick in range(limit):
        if choosing(session):
            return observe(session)
        session.run(1,(8,) if tick%60<4 else ())
    raise AssertionError(('ChooseAction timeout',observe(session)))


def choose_fight(session):
    for _ in range(4):
        pulse(session,8,35)
        if session.read(INPUT,1)==b'\x14':
            return
    raise AssertionError(('ChooseMove timeout',observe(session)))
