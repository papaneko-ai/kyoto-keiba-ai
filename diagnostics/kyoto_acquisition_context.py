"""Meeting identity and source roles, not date-based capability gates."""
import re
from datetime import datetime

def valid_meeting_day(day):
    if not isinstance(day,str) or not re.fullmatch(r"[0-9]{8}",day):
        return False
    try:
        datetime.strptime(day,"%Y%m%d")
        return True
    except ValueError:
        return False

def require_meeting_day(day):
    if not valid_meeting_day(day):
        raise ValueError("invalid_meeting_date")
    return day

def official_hosts(channel):
    return {"PC":("jra.jp","www.jra.go.jp"),"SP":("sp.jra.jp","app.jra.jp")}.get(channel,())
