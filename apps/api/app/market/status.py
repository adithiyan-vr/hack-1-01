from datetime import datetime, time, timedelta, timezone
from typing import Optional

try:
    from zoneinfo import ZoneInfo
    IST_TZ = ZoneInfo("Asia/Kolkata")
except Exception:
    IST_TZ = timezone(timedelta(hours=5, minutes=30))

from app.schemas import MarketStatusResponse

MARKET_OPEN_TIME = time(9, 15)
MARKET_CLOSE_TIME = time(15, 30)
WEEKDAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def compute_market_status(now_utc: Optional[datetime] = None) -> MarketStatusResponse:
    """Compute NSE market open/closed status in IST (Mon-Fri 09:15-15:30 IST)."""
    if now_utc is None:
        now_ist = datetime.now(IST_TZ)
    else:
        if now_utc.tzinfo is None:
            now_utc = now_utc.replace(tzinfo=timezone.utc)
        now_ist = now_utc.astimezone(IST_TZ)

    weekday = now_ist.weekday()  # 0=Mon .. 6=Sun
    current_t = now_ist.time()

    is_weekday = weekday < 5
    is_open = is_weekday and (MARKET_OPEN_TIME <= current_t <= MARKET_CLOSE_TIME)

    if is_open:
        next_change = "Closes today 15:30 IST"
    elif is_weekday and current_t < MARKET_OPEN_TIME:
        next_change = "Opens today 09:15 IST"
    else:
        # Advance to next weekday (Mon-Fri)
        days_ahead = 1
        while (weekday + days_ahead) % 7 >= 5:
            days_ahead += 1
        next_day_idx = (weekday + days_ahead) % 7
        day_label = "tomorrow" if days_ahead == 1 else WEEKDAY_NAMES[next_day_idx]
        next_change = f"Opens {day_label} 09:15 IST"

    return MarketStatusResponse(
        open=is_open,
        session="9:15-15:30 IST",
        next_change=next_change,
        holiday_note="NSE regular hours Mon–Fri; market holidays not tracked",
    )
