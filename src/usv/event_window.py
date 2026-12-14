"""Cat timeline log thanh cac CUA SO theo moc USV_MARK.

MOT nut mot buoc: moc cua buoc sau chinh la diem ket cua buoc truoc. Spec 40-60
event thi cach nay tiet kiem mot nua so lan bam ma khong mat thong tin gi.

Vi sao cat theo moc trong LOG chu khong theo gio host: dong USV_MARK nam chung
timeline voi event nen khong phai dong bo clock host/device. Da verify tren may.

R4 - event ban sat luc bam moc: KHONG tu doi cua so cho no (doan la sai), ma gan
co `near_edge` de report noi ra, tester tu phan.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace

from .event_clock import to_ms
from .fa_event_parse import Marker, ObservedEvent, parse_log

# Nhan moc: "<ten event spec> | <van xuoi cot Triggered>".
_SEP = " | "
# Moc CU BAM kich hoat: chen ngay truoc lenh input cua buoc kich hoat trong
# case. Khong cat cua so - chi danh dau thoi diem ben trong cua so de cham
# event ban DUNG LUC bam hay khong (xem checks/event_timing).
TAP_PREFIX = "@bấm "
# Event cach bien duoi nguong nay -> ghi chu "sat bien". 250ms la SO DOAN, chua
# do tren phien that; giu nho de it gan co oan, va bao ra chu khong tu xu ly.
EDGE_MS = 250.0


def mark_label(spec_event: str, note: str = "") -> str:
    """Nhan de chen vao logcat. Ghep de mot dong log noi du ca hai."""
    return f"{spec_event}{_SEP}{note}" if note else spec_event


def split_label(label: str) -> tuple[str, str]:
    spec_event, _, note = (label or "").partition(_SEP)
    return spec_event.strip(), note.strip()


@dataclass(frozen=True, slots=True)
class Window:
    """Mot buoc: tu luc bam moc den luc bam moc sau (hoac Dung ghi)."""

    spec_event: str
    note: str = ""
    events: tuple[ObservedEvent, ...] = ()
    start_ms: float | None = None
    end_ms: float | None = None
    near_edge: tuple[str, ...] = ()   # ten event nam sat bien cua so
    # Gia tri case DOI HOI cho lan chay nay. Rong khi tester bam moc tay.
    #
    # Spec noi placement_name DUOC PHEP la result/exit_click/app_shortcut/home;
    # con mot case lai app toi DUNG MOT trong bon cho do nen no biet lan nay
    # PHAI ra gia tri nao. Cham theo case thi chat hon cham theo spec.
    expect_params: dict[str, str] = field(default_factory=dict)
    # Moc cu bam kich hoat (TAP_PREFIX) cuoi cung trong cua so, va ten buoc.
    tap_ms: float | None = None
    tap_step: str = ""
    # Nguong tre toi da case khai rieng (flow `max_delay_ms`); None = mac dinh.
    max_delay_ms: float | None = None
    # Log phien (mot lan chay) cua cua so nay + co chat luong cua RIENG log do.
    # Chi dat khi gop `--base`: cua so cu khong duoc chiu co cua luot moi (luot
    # moi co the chet stream, cua so cu thi khong). None = dung co cap luot chay.
    source: str = ""
    fa_silent: bool | None = None
    stream_died: bool | None = None
    app_seen: bool | None = None

    def flag(self, name: str, run_value: bool) -> bool:
        """Co chat luong cua cua so nay, roi moi toi co cap luot chay."""
        own = getattr(self, name)
        return run_value if own is None else own

    def named(self, name: str) -> tuple[ObservedEvent, ...]:
        return tuple(e for e in self.events if e.name == name and e.from_app)

    @property
    def app_events(self) -> tuple[ObservedEvent, ...]:
        return tuple(e for e in self.events if e.from_app)

    def payload(self) -> dict:
        return {"spec_event": self.spec_event, "note": self.note,
                "event_count": len(self.events),
                "events": [e.payload() for e in self.events],
                "near_edge": list(self.near_edge),
                "expect_params": self.expect_params}


def with_expectations(windows: tuple[Window, ...],
                      expectations: dict[str, dict[str, str]]) -> tuple[Window, ...]:
    """Gan gia tri case doi hoi vao cua so, tra cuu theo `note`.

    Tra cuu theo `note` chu khong theo THU TU: mot step that bai thi case do
    khong chen moc, nen so cua so it hon so case va zip theo thu tu se gan lech
    - gan lech con te hon khong gan.
    """
    return tuple(
        replace(w, expect_params=expectations[w.note])
        if w.note in expectations else w
        for w in windows
    )


def _edge_names(events: list[ObservedEvent], start: float | None,
                end: float | None) -> tuple[str, ...]:
    out = []
    for event in events:
        stamp = to_ms(event.timestamp, start if start is not None else end)
        if stamp is None:
            continue
        if start is not None and abs(stamp - start) <= EDGE_MS:
            out.append(event.name)
        elif end is not None and abs(end - stamp) <= EDGE_MS:
            out.append(event.name)
    return tuple(dict.fromkeys(out))


def with_delays(windows: tuple[Window, ...],
                delays: dict[str, float]) -> tuple[Window, ...]:
    """Gan nguong tre rieng cua case vao cua so, tra cuu theo `note`."""
    return tuple(replace(w, max_delay_ms=delays[w.note]) if w.note in delays else w
                 for w in windows)


AFTER_PREFIX = "sau event "


def with_after_events(windows: tuple[Window, ...],
                      after: dict[str, str]) -> tuple[Window, ...]:
    """Case khai `after_event`: moc thoi diem = lan ban GAN NHAT cua event do
    TRUOC lan ban dau cua event duoc cham ("ban ngay sau X"). Vd limit_reached_
    view: gen_gate dau tien (unlock_sheet) khong phai moc, gen_gate ngay truoc
    no (limit_reached) moi la moc. Khong co X nao truoc -> moc = luc mo cua
    so, event se bi bao tre: app ban ma khong co X dan truoc."""
    out = []
    for w in windows:
        ten = after.get(w.note)
        if not ten:
            out.append(w)
            continue
        dich = next((to_ms(e.timestamp, w.start_ms) for e in w.app_events
                     if e.name == w.spec_event), None)
        moc = None
        for e in w.app_events:
            stamp = to_ms(e.timestamp, w.start_ms)
            if e.name == ten and stamp is not None and (dich is None or stamp <= dich):
                moc = stamp
        out.append(replace(w, tap_ms=moc if moc is not None else w.start_ms,
                           tap_step=AFTER_PREFIX + ten))
    return tuple(out)


def _unrolled(timestamps: list[str]) -> list[float | None]:
    """Gio theo THU TU FILE, moi gio so voi gio truoc no: qua giao thua (31/12 ->
    01/01) thi gio nho di mot khoang lon, cong them mot nam cho phan sau."""
    out: list[float | None] = []
    prev: float | None = None
    for stamp in timestamps:
        value = to_ms(stamp, prev)
        out.append(value)
        if value is not None:
            prev = value
    return out


def cut(events: list[ObservedEvent], markers: list[Marker]) -> tuple[Window, ...]:
    """Cat theo moc. Event truoc moc dau tien bi bo - chua bat dau buoc nao."""
    taps = [m for m in markers if m.label.startswith(TAP_PREFIX)]
    markers = [m for m in markers if not m.label.startswith(TAP_PREFIX)]
    if not markers:
        return ()

    bounds: list[tuple[Marker, float | None, float | None]] = []
    stamps = _unrolled([m.timestamp for m in markers])
    ref = next((x for x in stamps if x is not None), None)
    for i, marker in enumerate(markers):
        start = stamps[i]
        end = stamps[i + 1] if i + 1 < len(stamps) else None
        bounds.append((marker, start, end))

    windows: list[Window] = []
    for marker, start, end in bounds:
        inside = []
        for event in events:
            stamp = to_ms(event.timestamp, ref)
            if stamp is None or start is None:
                continue
            if stamp < start:
                continue
            if end is not None and stamp >= end:
                continue
            inside.append(event)
        spec_event, note = split_label(marker.label)
        tap_ms, tap_step = None, ""
        # Moc CUOI CUNG trong cua so: cu bam co HIEU LUC. Do that 06/10: bam X
        # ad cuoi lan dau khong thoat, lan hai moi thoat va gen_start ban 186 ms
        # sau lan hai. Moc chi ghi khi da tim thay node, nen moc lap lai luon
        # la cu bam that.
        for tap in taps:
            stamp = to_ms(tap.timestamp, ref)
            if stamp is None or start is None or stamp < start:
                continue
            if end is not None and stamp >= end:
                continue
            tap_ms, tap_step = stamp, tap.label[len(TAP_PREFIX):]
        windows.append(Window(
            spec_event=spec_event, note=note, events=tuple(inside),
            start_ms=start, end_ms=end, near_edge=_edge_names(inside, start, end),
            tap_ms=tap_ms, tap_step=tap_step,
        ))
    return tuple(windows)


def cut_log(text: str) -> tuple[Window, ...]:
    events, markers = parse_log(text)
    return cut(events, markers)


# Nhan cua cua so o che do nhanh - de report va UI phan biet duoc voi cua so
# cat theo moc.
WHOLE_SESSION = "cả phiên ghi"


def whole_session(spec_events: tuple[str, ...],
                  events: list[ObservedEvent]) -> tuple[Window, ...]:
    """Che do NHANH: khong danh dau buoc, moi event trong spec mot cua so trum
    ca phien ghi.

    Danh doi co y: mat kha nang biet event ban DUNG LUC hay khong - khong co
    bien buoc thi khong co gi de so. Bu lai tester chi bam Ghi roi thao tac tu
    do, khong phai bam moc tung buoc.

    Va vi mot phien dai co the vao ra cung mot man nhieu lan, nguoi goi PHAI tat
    check ban trung o che do nay - xem CheckConfig.with_option.
    """
    stamps = [x for x in _unrolled([e.timestamp for e in events]) if x is not None]
    start = min(stamps) if stamps else None
    end = max(stamps) if stamps else None
    return tuple(
        Window(spec_event=name, note=WHOLE_SESSION, events=tuple(events),
               start_ms=start, end_ms=end)
        for name in spec_events
    )


def windows_for(spec_events: tuple[str, ...], events, markers) -> tuple[tuple, bool]:
    """(cua so, da_gom_ca_phien) - SUY RA tu viec co moc hay khong.

    Suy ra thay vi bat nguoi dung chon truoc: mot o tick "che do nhanh" bat ho
    quyet dinh khi chua biet minh co bam moc hay khong, va tick sai thi im
    lang - bo tick roi quen bam moc se ra 0 cua so, moi dong thanh "chua test",
    mot bao cao rong trong nhu that.

    Co moc  -> cat theo moc, cham duoc ca THOI DIEM va ban trung theo buoc.
    Khong   -> khong co bien buoc nao de so, gom ca phien cho tung event.
    """
    if markers:
        return cut(events, markers), False
    app_events = [e for e in events if e.from_app]
    return whole_session(spec_events, app_events), True
