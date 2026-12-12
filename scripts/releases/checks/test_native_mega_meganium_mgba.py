"""Two real Mega Meganium turns and field return with the dual-profile owner."""


def field_ready(session):
    status=session.status()
    return status['context_mode']==0 and status['script_status']==2 and status['context2_enabled']==0
