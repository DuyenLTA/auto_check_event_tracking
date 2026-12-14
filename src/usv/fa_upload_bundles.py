"""Doi chieu dong `Logging event` voi payload upload Firebase de biet event cua APP NAO
va param THAT cua no.

FA-SVC do Play Services in cho MOI app dung Firebase, nen logcat co the lan event
app khac. Moi `bundle {` trong batch upload co `app_id: <package>` va cac
`event {}` kem `timestamp_millis` (epoch). Hai viec rut ra tu do:

1. Event khop (ten + gio + moi param) voi bundle cua app KHAC -> bo.
2. Gia tri chuoi chua `, key=` bi `fa_event_parse` tach thanh param gia; khi event
   co trong bundle cua app minh thi lay param/gia tri/kieu tu proto.

Gio: proto la epoch, dong log la gio may khong nam. Moi bundle co mot moc chung
(`upload_timestamp_millis` ~ gio dong log in no) -> hieu so mod 1 ngay, nen
khong can biet mui gio. Event khong co trong bundle nao (batch gui sau khi
ket thuc ghi) giu nguyen cach cham cu, khong bao gio bi coi la FAIL vi no.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace

from .event_clock import to_ms
from .event_system_params import strip_system

DAY_MS = 86_400_000
# Dong log in luc ban, proto ghi luc tao event: lech toi da ~0.4s do duoc that.
TS_WINDOW_MS = 1000.0

_BODY = re.compile(r"FA-SVC\s*(?:\(\s*\d+\s*\))?\s*:\s?(?P<body>.*)$")
_LINE_TIME = re.compile(r"^(\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{3})")
_SHORT = re.compile(r"\(.*\)$")
_VALUE = re.compile(r"^(?P<kind>string|int|double)_value:\s?(?P<value>.*)$")


@dataclass(slots=True)
class Bundle:
    app_id: str = ""
    delta: float | None = None        # gio log - epoch (mod ngay) cua bundle nay


@dataclass(slots=True)
class UploadedEvent:
    bundle: Bundle
    name: str = ""
    ts_ms: int | None = None          # epoch, tu `timestamp_millis`
    params: dict[str, tuple[str, str]] | None = None
    used: bool = False


def _int(text: str) -> int | None:
    try:
        return int(text.strip())
    except ValueError:
        return None


def parse_bundles(text: str) -> list[UploadedEvent]:
    out: list[UploadedEvent] = []
    stack: list[str] = []
    bundle = Bundle()
    cur: UploadedEvent | None = None
    param = ""
    for line in text.splitlines():
        match = _BODY.search(line)
        if match is None:
            continue
        body = match.group("body").strip()
        if body.endswith("{"):
            kind = body[:-1].strip()
            stack.append(kind)
            if kind == "bundle":
                bundle = Bundle()
            elif kind == "event":
                cur = UploadedEvent(bundle=bundle, params={})
            elif kind == "param":
                param = ""
            continue
        if body == "}":
            closed = stack.pop() if stack else ""
            if closed == "event":
                if cur is not None and cur.name:
                    out.append(cur)
                cur = None
            continue
        top = stack[-1] if stack else ""
        if top == "bundle":
            if body.startswith("app_id:"):
                bundle.app_id = body[7:].strip()
            elif body.startswith("upload_timestamp_millis:"):
                stamp = _LINE_TIME.match(line)
                log_ms = to_ms(stamp.group(1)) if stamp else None
                up = _int(body.split(":", 1)[1])
                if log_ms is not None and up is not None:
                    bundle.delta = (log_ms - up) % DAY_MS
        elif top == "event" and cur is not None:
            if body.startswith("name:"):
                cur.name = _SHORT.sub("", body[5:].strip())
            elif body.startswith("timestamp_millis:"):
                cur.ts_ms = _int(body.split(":", 1)[1])
        elif top == "param" and cur is not None:
            if body.startswith("name:"):
                param = _SHORT.sub("", body[5:].strip())
            else:
                value = _VALUE.match(body)
                if value and param:
                    cur.params[param] = (value.group("kind"), value.group("value").strip())
    return out


def _gap_ms(event, up: UploadedEvent) -> float | None:
    """Lech (ms) giua gio dong log va gio proto, cung truc; None neu thieu du lieu."""
    log_ms = to_ms(event.timestamp)
    if log_ms is None or up.ts_ms is None or up.bundle.delta is None:
        return None
    diff = (log_ms - up.ts_ms - up.bundle.delta + DAY_MS / 2) % DAY_MS - DAY_MS / 2
    return abs(diff)


def _consistent(event, up: UploadedEvent) -> bool:
    """Moi param dong log deu co trong proto, cung gia tri. Bool in `true` con proto
    la int 1 thi KHONG khop - an toan: chi mat kieu/khong bo, khong bo nham."""
    return all(k in up.params and up.params[k][1] == v for k, v in event.params.items())


def _pick(event, candidates: list[UploadedEvent], *, exact: bool) -> UploadedEvent | None:
    """Cung ten, gan gio nhat trong cua so. Proto khong co gio -> lay cai dau theo
    thu tu (xep sau cac ung vien co gio). `exact`: bat buoc moi param khop."""
    best, best_score = None, None
    for up in candidates:
        if up.used or up.name != event.name or (exact and not _consistent(event, up)):
            continue
        gap = _gap_ms(event, up)
        if gap is None:
            if up.ts_ms is not None:
                continue                  # co gio ma khong so duoc -> khong doan
            score = float("inf")
        elif gap > TS_WINDOW_MS:
            continue
        else:
            score = gap
        if best is None or score < best_score:
            best, best_score = up, score
    return best


def reconcile(events: list, text: str, package: str = "") -> list:
    """Bo event app khac, sua param bi tach sai, gan kieu. Tra list moi."""
    uploads = parse_bundles(text)
    if not uploads:
        return events
    foreign_seen = bool(package) and any(
        u.bundle.app_id not in ("", package) for u in uploads)
    mine = [u for u in uploads if not package or u.bundle.app_id in ("", package)]
    out = []
    for event in events:
        if event.truncated:
            out.append(event)
            continue
        hit = _pick(event, uploads, exact=True)
        if hit is not None:
            hit.used = True
            if package and hit.bundle.app_id not in ("", package):
                continue                          # event cua app khac
            out.append(replace(event, param_types=_types(hit)))
            continue
        hit = _pick(event, mine, exact=False) if _has_fake_keys(event, mine) else None
        if hit is not None:
            hit.used = True
            out.append(_from_proto(event, hit))
        elif foreign_seen and event.from_app:
            out.append(replace(event, app_unknown=True))
        else:
            out.append(event)
    return out


def _types(up: UploadedEvent) -> dict[str, str]:
    return {k: kind for k, (kind, _) in up.params.items()}


def _has_fake_keys(event, mine: list[UploadedEvent]) -> bool:
    """Co param dong log ma proto cung ten khong co -> dau hieu bi tach sai."""
    named = [u for u in mine if u.name == event.name and not u.used]
    return bool(event.raw_params) and any(
        k not in u.params for u in named for k in event.raw_params)


def _from_proto(event, up: UploadedEvent):
    raw = {k: v for k, (_, v) in up.params.items()}
    return replace(event, raw_params=raw, params=strip_system(raw),
                   param_types=_types(up))
