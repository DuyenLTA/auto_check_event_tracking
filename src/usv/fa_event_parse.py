"""Mot dong logcat -> ObservedEvent hoac Marker.

Dinh dang do duoc that tren AIP922 (SDK 181006):

    09-08 15:40:26.202 V/FA-SVC ( 9320): Logging event: origin=app,
        name=rating_placement_viewed,
        params=Bundle[{placement_name=home, ga_event_origin(_o)=app,
                       ga_screen_class(_sc)=AIP922...Activity}]

Ba diem da do, dung doan lai:

1. Event nam o tag `FA-SVC`, 67/67. Tag `FA` chi in `Logging telemetry for
   logEvent from database` - dung so lan nhung KHONG kem params. Van nhan dang
   `Logging event (FE):` cua tag FA de ben qua version SDK khac, roi dedupe.

2. `origin` la truong hang nhat: `app` 42 (app tu goi - pham vi spec),
   `auto` 8 (screen_view, session_start, user_engagement), `am` 17 (ad_query).
   Phan loai bang ORIGIN chu khong bang danh sach ten event -> ben hon nhieu.

3. Param KHONG duoc tach bang `split(", ")`. Gia tri chuoi chua dau phay se vo.
   Do that: `ump_request_failed.error_msg` dai 513 B chua `:`, `;`, backtick,
   dau cham. Dung lookahead: chi cat o `, ` nao DUNG TRUOC mot `key=`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .event_clock import to_ms
from .event_system_params import strip_system
from .fa_upload_bundles import reconcile
from .fa_upload_types import annotate

# `Logging event: origin=app,name=X,params=Bundle[{...}]` (FA-SVC)
# hoac `Logging event (FE): X, Bundle[{...}]` (tag FA o mot so version SDK)
_SVC = re.compile(
    r"Logging event: origin=(?P<origin>\w+),name=(?P<name>[^,]+),"
    r"params=Bundle\[\{(?P<body>.*)\}\]\s*$")
_FE = re.compile(r"Logging event \(FE\): (?P<name>[^,]+), Bundle\[\{(?P<body>.*)\}\]\s*$")
# Dong bi logcat cat: mo Bundle ma khong dong.
_OPEN_BUNDLE = re.compile(r"params=Bundle\[\{|Bundle\[\{")
_MARKER = re.compile(r"/USV_MARK\s*\(\s*\d+\s*\):\s*(?P<label>.*?)\s*$")
_TIME = re.compile(r"^(?P<ts>\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{3})")
# Cat `, ` chi khi phia sau la mot `key=` -> gia tri chua dau phay khong bi vo.
_SPLIT = re.compile(r",\s+(?=[A-Za-z_][\w.]*(?:\([^)]*\))?=)")
# Dong FE: ten event nam ngay sau `Logging event (FE): `, khong lan voi param.
_FE_NAME = re.compile(r"Logging event \(FE\): (?P<name>[^,]+)")
# FE va FA-SVC la hai dong in cua CUNG mot event (khac process, lech gio vai ms).
FE_DEDUPE_MS = 2000.0
# Bo hau to ngoac: `session_start(_s)` -> `session_start`, `ga_screen_class(_sc)`.
_SHORT = re.compile(r"\(.*\)$")

ORIGIN_APP = "app"


@dataclass(frozen=True, slots=True)
class ObservedEvent:
    """Mot event app that ban ra."""

    name: str
    origin: str
    params: dict[str, str]          # da bo param he thong
    raw_params: dict[str, str]      # con nguyen, de chan doan
    timestamp: str = ""
    truncated: bool = False
    # Kieu that tung param ('string'/'int'/'double') doc tu payload upload -
    # rong neu batch chua kip gui trong phien ghi. Xem fa_upload_types.
    param_types: dict[str, str] = field(default_factory=dict)
    # True khi doc tu dong `Logging event (FE)` thay vi FA-SVC.
    via_fe: bool = False
    # Log phien nao sinh ra event nay. Rong = luot chay hien tai; chi dat khi gop
    # `--base` de event cua luot cu khong lan sang cham case cua luot moi.
    source: str = ""
    # True khi log co upload cua app KHAC nhung event nay khong khop bundle nao -
    # khong xac dinh duoc no la cua app dang test (chi de bao, khong doi diem).
    app_unknown: bool = False

    @property
    def from_app(self) -> bool:
        """`origin=app` = app tu goi logEvent -> pham vi spec doi chieu."""
        return self.origin == ORIGIN_APP

    @property
    def screen_class(self) -> str:
        """Activity dang hien, Firebase gan san. Dung cho cot Screen Name."""
        for key in ("ga_screen_class", "firebase_screen_class"):
            if key in self.raw_params:
                return self.raw_params[key]
        return ""

    def payload(self) -> dict:
        return {"name": self.name, "origin": self.origin, "params": self.params,
                "timestamp": self.timestamp, "truncated": self.truncated,
                "screen_class": self.screen_class}


@dataclass(frozen=True, slots=True)
class Marker:
    """Moc tester/script chen vao logcat de cat cua so."""

    label: str
    timestamp: str = ""


def _timestamp(line: str) -> str:
    match = _TIME.match(line)
    return match.group("ts") if match else ""


def _split_top_level(body: str) -> list[str]:
    """Cat theo `_SPLIT` nhung CHI o do sau ngoac 0: `items=[Bundle[{a=1, b=2}]]`
    la mot param, khong phai hai. `last` luon la diem cat o do sau 0 nen moi lan
    dem lai tu `last`."""
    parts: list[str] = []
    last = 0
    for match in _SPLIT.finditer(body):
        if _depth(body[last:match.start()]) <= 0:
            parts.append(body[last:match.start()])
            last = match.end()
    parts.append(body[last:])
    return parts


def _depth(chunk: str) -> int:
    depth = 0
    for ch in chunk:
        if ch in "[{":
            depth += 1
        elif ch in "]}":
            depth -= 1
    return depth


def parse_params(body: str) -> dict[str, str]:
    out: dict[str, str] = {}
    if not body.strip():
        return out
    for part in _split_top_level(body):
        if "=" not in part:
            continue
        key, value = part.split("=", 1)
        out[_SHORT.sub("", key.strip())] = value
    return out


def parse_line(line: str) -> ObservedEvent | Marker | None:
    marker = _MARKER.search(line)
    if marker:
        return Marker(label=marker.group("label"), timestamp=_timestamp(line))

    match = _SVC.search(line)
    via_fe = False
    origin = match.group("origin") if match else ORIGIN_APP
    if match is None:
        match = _FE.search(line)
        via_fe = match is not None
    if match is None:
        # Mo Bundle ma khong dong -> logcat cat mat duoi (tran payload 4068 B).
        # Tra ve event co co `truncated` thay vi None: neu bo im lang thi check
        # se bao "thieu param" cho mot dong that ra co du param.
        if _OPEN_BUNDLE.search(line) and "Logging event" in line:
            name = _event_name_of_truncated(line)
            if name:
                return ObservedEvent(name=name, origin=origin, params={},
                                     raw_params={}, timestamp=_timestamp(line),
                                     truncated=True)
        return None

    raw = parse_params(match.group("body"))
    return ObservedEvent(
        name=_SHORT.sub("", match.group("name").strip()),
        origin=origin, params=strip_system(raw), raw_params=raw,
        timestamp=_timestamp(line), via_fe=via_fe,
    )


def _event_name_of_truncated(line: str) -> str:
    # Dong FE: ten nam sau `Logging event (FE): `; `name=` o day se khop nham
    # param nhu `placement_name=`.
    match = _FE_NAME.search(line) or re.search(r"\bname=([^,]+)", line)
    return _SHORT.sub("", match.group(1).strip()) if match else ""


def parse_log(text: str, package: str = "") -> tuple[list[ObservedEvent], list[Marker]]:
    """Ca file log -> event + marker.

    Moi dong FA-SVC la mot lan ban that: KHONG gop theo (gio, ten) vi hai lan
    ban cung mili-giay la ban trung that can bao. Dong FE (tag FA, process khac,
    gio lech) chi bi bo khi co dong FA-SVC cung ten + cung param trong
    FE_DEDUPE_MS; neu log khong co dong FA-SVC nao thi giu het FE.

    `package` (neu biet): bo event khop bundle upload cua app khac, xem
    fa_upload_bundles.
    """
    items: list[ObservedEvent] = []
    markers: list[Marker] = []
    for line in text.splitlines():
        item = parse_line(line)
        if isinstance(item, Marker):
            markers.append(item)
        elif isinstance(item, ObservedEvent):
            items.append(item)
    items = reconcile(_drop_fe_twins(items), text, package)
    return annotate(items, text), markers


def _drop_fe_twins(items: list[ObservedEvent]) -> list[ObservedEvent]:
    svc = [e for e in items if not e.via_fe]
    if not svc:
        return items
    by_name: dict[str, list[tuple[float, dict]]] = {}
    for e in svc:
        stamp = to_ms(e.timestamp)
        if stamp is not None:
            by_name.setdefault(e.name, []).append((stamp, e.raw_params))
    out = []
    for e in items:
        if e.via_fe and _has_twin(e, by_name.get(e.name, ())):
            continue
        out.append(e)
    return out


def _has_twin(fe: ObservedEvent, candidates) -> bool:
    stamp = to_ms(fe.timestamp)
    if stamp is None:
        return False
    return any(abs(c_stamp - stamp) <= FE_DEDUPE_MS
               and _same_params(fe.raw_params, c_params)
               for c_stamp, c_params in candidates)


def _same_params(fe: dict, svc: dict) -> bool:
    """So tren cac param FE co: FE co the thieu param he thong (ga_*)."""
    return all(svc.get(k) == v for k, v in fe.items())
