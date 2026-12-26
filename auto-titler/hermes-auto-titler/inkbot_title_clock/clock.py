"""InkBot: deterministic suffix from the stored Unix session start, never the model."""
from datetime import datetime
from zoneinfo import ZoneInfo


def format_title(value, started_at):
    if not value or not isinstance(started_at, (float, int)) or started_at <= 0:
        return None
    try:
        stamp = datetime.fromtimestamp(started_at, ZoneInfo('Asia/Shanghai'))
    except (ValueError, OverflowError, OSError, KeyError):
        return None
    parts = [item.strip() for item in value.replace('|', '｜').split('｜')]
    if len(parts) == 1:
        parts.insert(0, '通用')
    if not all(parts[:2]):
        return None
    return '｜'.join([*parts[:2], stamp.strftime('%y-%m-%d｜%H-%M')])
