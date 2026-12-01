"""Pure helpers for stay-aware search: date params, booking-widget text, category slugs.

Everything here is testable without a browser. The booking widget parser works on
the visible page text (``Цены по датам`` block) rather than on markup, because the
travel pages rebuild their DOM constantly: chips like ``18 000 ₽ / 3—7 января``
stay recognisable in text even when class names change.
"""

from __future__ import annotations

import datetime as dt
import json
import re
from urllib.parse import quote

from avito_mcp.browser import AvitoError

_INVISIBLE = re.compile(r"[\u2060\u200b\u200c\u200d]")

# Price chip: "18 000 ₽", optional discount "−18%", then a day range.
# Ranges may cross months ("31 дек—4 янв") or carry a full month ("3—7 января").
_WINDOW_RE = re.compile(
    r"(\d[\d\s\u00a0]{2,9})\s?₽"
    r"(?:\s*[−–-]\s*\d+\s*%)?"
    r"\s*(\d{1,2})\s*(?:[а-яё]{3,}\s*)?"
    r"[—–-]\s*(\d{1,2})\s*([а-яё]{3,})"
)


def validate_date(value: str, field: str) -> str:
    """Accepts YYYY-MM-DD, returns it normalised, raises AvitoError otherwise."""
    try:
        return dt.date.fromisoformat(value.strip()).isoformat()
    except ValueError:
        raise AvitoError(f"{field}: ожидается дата в формате YYYY-MM-DD, получено {value!r}") from None


def nights_between(check_in: str, check_out: str) -> int:
    a = dt.date.fromisoformat(validate_date(check_in, "check_in"))
    b = dt.date.fromisoformat(validate_date(check_out, "check_out"))
    if b <= a:
        raise AvitoError("check_out должен быть позже check_in")
    return (b - a).days


def stay_params(check_in: str | None, check_out: str | None, guests: int = 2) -> list[str]:
    """URL params that make Avito show prices for specific dates.

    These are the params the travel pages honour: ``checkIn``/``checkOut`` plus a
    ``guestsDetailed`` JSON. Anything else (startDate/endDate, from/to) is silently
    ignored by Avito — which looks like success and yields prices for the wrong dates.
    """
    if bool(check_in) != bool(check_out):
        raise AvitoError("check_in и check_out нужно указывать вместе")
    if not check_in:
        return []
    ci = validate_date(check_in, "check_in")
    co = validate_date(check_out, "check_out")
    nights_between(ci, co)  # ordering check
    if not 1 <= guests <= 16:
        raise AvitoError("guests: от 1 до 16")
    guests_json = json.dumps(
        {"version": 1, "totalCount": guests, "adultsCount": guests, "children": []},
        separators=(",", ":"),
    )
    return [f"guestsDetailed={quote(guests_json, safe='')}", f"checkIn={ci}", f"checkOut={co}"]


def with_stay_params(url: str, check_in: str | None, check_out: str | None, guests: int = 2) -> str:
    params = stay_params(check_in, check_out, guests)
    if not params:
        return url
    sep = "&" if "?" in url else "?"
    return url + sep + "&".join(params)


def control_window(check_in: str, offset_days: int = 60, length_nights: int = 4) -> tuple[str, str]:
    """A far-away window used as a positive control when requested dates get no price:
    if the control window prices fine, the params work and the requested dates are
    genuinely unbookable; if it doesn't, the params were ignored."""
    a = dt.date.fromisoformat(check_in) + dt.timedelta(days=offset_days)
    b = a + dt.timedelta(days=length_nights)
    return a.isoformat(), b.isoformat()


def parse_booking_text(text: str) -> dict:
    """Parses the ``Цены по датам`` widget zone from a travel listing's page text.

    Returns ``{"found": False}`` when there is no widget at all. Distinguishes three
    widget states is the caller's job (:func:`booking_status`): the widget falls back
    to near-term default chips both when dates are unbookable and when they were not
    applied.
    """
    t = _INVISIBLE.sub("", text or "")
    i = t.find("Цены по датам")
    if i < 0:
        i = t.find("Выбрать даты")
    if i < 0:
        return {"found": False}
    zone = t[i : i + 1200]
    windows = []
    for m in _WINDOW_RE.finditer(zone):
        price_raw = re.sub(r"[\s\u00a0]", "", m.group(1))
        windows.append(
            {
                "price": int(price_raw),
                "from_day": int(m.group(2)),
                "to_day": int(m.group(3)),
                "month": m.group(4),
                "raw": m.group(0).replace("\n", " ").strip(),
            }
        )
    out: dict = {
        "found": True,
        "button": "Забронировать" if "Забронировать" in zone else ("Выбрать даты" if "Выбрать даты" in zone else ""),
        "windows": windows,
    }
    for key, pattern in (
        ("cancellation", r"Бесплатная отмена до[^\n]*"),
        ("payment", r"(?:Мгновенная бронь[^\n]*|Оплата после подтверждения брони)"),
        ("min_nights", r"минимум \d+ ноч[а-яё]*"),
        ("bonuses", r"\+\d[\d\s]*бонус[а-яё ]*"),
    ):
        m = re.search(pattern, zone)
        if m:
            out[key] = m.group(0).strip()
    return out


def find_window(booking: dict, check_in: str, check_out: str) -> dict | None:
    """The chip matching the requested range, matched by day numbers."""
    if not booking.get("found"):
        return None
    d1 = int(check_in[8:10])
    d2 = int(check_out[8:10])
    return next((w for w in booking.get("windows", []) if w["from_day"] == d1 and w["to_day"] == d2), None)


def booking_status(
    booking: dict,
    check_in: str | None,
    check_out: str | None,
    control: dict | None = None,
) -> str:
    """One word on whether the requested stay can be booked.

    ``available_for_dates`` — the widget priced the requested window.
    ``unavailable_for_dates`` — the widget works (control window priced) but has no
    price for the requested window: booked out or not rentable on those dates.
    ``dates_not_applied`` — even the control window got no price; the widget ignored
    the params or the listing has no online calendar at all.
    ``no_booking_widget`` — this page has no booking block.
    """
    if not check_in:
        return "no_dates_requested"
    if not booking.get("found"):
        return "no_booking_widget"
    if find_window(booking, check_in, check_out):
        return "available_for_dates"
    if control:
        if control.get("windows_found"):
            return "unavailable_for_dates"
        return "dates_not_applied"
    return "unresolved_needs_control_probe"


def clean_category_path(href: str, city: str) -> str | None:
    """Keeps a /{city}/category/... path, drops item pages and filter-hash suffixes."""
    h = (href or "").split("?")[0].split("#")[0].strip().rstrip("/")
    prefix = f"/{city.strip('/')}/"
    if not h.startswith(prefix):
        return None
    parts = [p for p in h[len(prefix) :].split("/") if p]
    cleaned: list[str] = []
    for p in parts:
        if "-ASgBAg" in p:  # filter blob segment, e.g. /nedorogo-ASgBAgICA0...
            break
        if re.search(r"_\d{6,}$", p) or not re.match(r"^[a-z0-9_]+$", p):
            return None  # item slug like 1-k._kvartira_25_m_1_krovat_2643549520
        cleaned.append(p)
    return "/".join(cleaned) if cleaned else None
