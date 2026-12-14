"""Check event_presence: event co ban khong, va co ban trung khong.

Ba muc ket luan, va cai thu ba la quan trong nhat:
  - co cua so, ban 1 lan          -> PASS
  - co cua so, ban 0 lan          -> FAIL_MISSING
  - co cua so, ban >1 lan         -> FAIL_DUPLICATE
  - KHONG cua so nao              -> NOT_TESTED (tester chua danh dau buoc)
  - ban NGOAI cua so cua no       -> NOT_VERIFIABLE (xem _ngoai_cua_so)

NOT_TESTED khong phai fail: tool chua do gi ca thi khong duoc ket luan gi ve app.
Khong do duoc thi khong ket luan - khong bao fail.

BAN TRUNG cham theo TUNG CUA SO, khong theo ca phien. Do that: `track_ad_request`
ban 17 lan trong mot lan mo app la binh thuong. Cham theo phien la bao oan.
"""

from __future__ import annotations

from ..check_models import CheckResult, Verdict
from ..event_spec_models import SpecSheet
from ..event_clock import to_ms
from ..event_window import Window


def run(spec: SpecSheet, windows: tuple[Window, ...], config,
        *, fa_silent: bool = False, stream_died: bool = False,
        app_seen_running: bool = True,
        session_events: tuple = ()) -> list[CheckResult]:
    setting = config.checks.get("event_presence")
    catch_duplicate = bool(setting.options.get("duplicate", True)) if setting else True

    out: list[CheckResult] = []
    by_event: dict[str, list[Window]] = {}
    for window in windows:
        by_event.setdefault(window.spec_event, []).append(window)

    if not app_seen_running and all(w.app_seen is None for w in windows):
        # Phai chan o NGOAI cung, truoc ca nhanh "co thay event": log FA-SVC do
        # Google Play Services in ra, KHONG phai process cua app (do tren may:
        # PID app 4524, moi dong "Logging event:" mang PID 31649 =
        # com.google.android.gms). Nen logcat khong noi duoc event thuoc app
        # nao. App khong he chay thi khong con gi de gan - "thay event" luc do
        # la thay event cua app KHAC, va bao PASS la PASS GIA.
        return [CheckResult(
            element=event.name, check="event_presence",
            verdict=Verdict.NOT_VERIFIABLE, expected="event được bắn ra",
            message=("App dưới test không chạy lần nào trong phiên ghi. Log "
                     "Firebase do Google Play Services in ra nên không cho "
                     "biết event thuộc app nào — event bắt được ở đây là của "
                     "app khác, không kết luận được gì về app này. Kiểm lại "
                     "tên package, và mở app SAU khi bấm Ghi."),
        ) for event in spec.events]

    # Cung ten event o nhieu hang spec (khac man hinh) -> chi mot lan cham, khong
    # in lap ket qua moi cua so theo so hang.
    seen_names: set[str] = set()
    for event in spec.events:
        if event.name in seen_names:
            continue
        seen_names.add(event.name)
        found = by_event.get(event.name, [])
        if not found:
            out.append(CheckResult(
                element=event.name, check="event_presence",
                verdict=Verdict.NOT_TESTED,
                expected="event được bắn ra",
                message=("Chưa đánh dấu bước nào cho event này nên tool chưa đo "
                         "gì — không kết luận được. Bấm nút "
                         f"{event.triggered or event.name!r} rồi làm động tác đó."),
            ))
            continue

        for window in found:
            hits = window.named(event.name)
            label = _label(event.name, window, len(found))
            # Gop `--base`: moi cua so mang co chat luong cua log no thuoc ve.
            w_fa_silent = window.flag("fa_silent", fa_silent)
            w_stream_died = window.flag("stream_died", stream_died)
            if not window.flag("app_seen", app_seen_running):
                out.append(CheckResult(
                    element=label, check="event_presence",
                    verdict=Verdict.NOT_VERIFIABLE, expected="event được bắn ra",
                    message=("App dưới test không chạy lần nào trong phiên ghi "
                             "của case này nên event bắt được là của app khác — "
                             "không kết luận được. Kiểm lại tên package."),
                ))
                continue
            if not hits:
                # fa_silent: khong doc duoc log Firebase thi khong the noi app
                # thieu event. Phan biet hai chuyen nay la ly do R3 ton tai.
                if w_stream_died:
                    # Phien ghi chet giua duong (rut may/adb dut) nen phan sau
                    # khong duoc ghi. "Khong thay event" luc nay khong noi gi
                    # ve app. Dat TRUOC fa_silent: dut stream la ly do manh hon.
                    out.append(CheckResult(
                        element=label, check="event_presence",
                        verdict=Verdict.NOT_VERIFIABLE,
                        expected="event được bắn ra",
                        message=("Phiên ghi bị đứt giữa đường (máy rớt khỏi "
                                 "USB hoặc adb dừng) nên phần sau không được "
                                 "ghi — không kết luận được là app thiếu "
                                 "event. Cắm lại máy và ghi lại."),
                    ))
                    continue
                if w_fa_silent:
                    out.append(CheckResult(
                        element=label, check="event_presence",
                        verdict=Verdict.NOT_VERIFIABLE,
                        expected="event được bắn ra",
                        message=("Không đọc được dòng log FA-SVC nào trong cả "
                                 "phiên ghi — rất có thể build này strip log "
                                 "Firebase, chứ không phải app thiếu event."),
                    ))
                    continue
                ngoai = _ngoai_cua_so(event.name, session_events, window.expect_params,
                                      windows, window.source)
                if ngoai:
                    out.append(CheckResult(
                        element=label, check="event_presence",
                        verdict=Verdict.NOT_VERIFIABLE,
                        expected="event được bắn ra",
                        actual=f"bắn {ngoai}, ngoài bước này",
                        message=(
                            "Event CÓ bắn trong phiên ghi nhưng không nằm trong "
                            "bước đã đánh dấu. Hai khả năng, tool không phân "
                            "biệt được: app bắn trước lúc bấm mốc (event bắn "
                            "ngay khi mở app thì không bước nào chứa nó), hoặc "
                            "app bắn ở bước khác. Muốn chấm chắc thì đừng đánh "
                            "dấu bước — chỉ bấm Ghi rồi thao tác."),
                    ))
                    continue
                out.append(CheckResult(
                    element=label, check="event_presence",
                    verdict=Verdict.FAIL_MISSING,
                    expected="event được bắn ra", actual="không bắn",
                    message=(f"Cả phiên ghi không có {event.name!r} lần nào; "
                             f"riêng bước này có {len(window.app_events)} event "
                             "khác được bắn."),
                ))
                continue

            if len(hits) > 1 and catch_duplicate:
                stamps = ", ".join(h.timestamp for h in hits)
                out.append(CheckResult(
                    element=label, check="event_presence",
                    verdict=Verdict.FAIL_DUPLICATE,
                    expected="bắn 1 lần", actual=f"bắn {len(hits)} lần",
                    delta=f"thừa {len(hits) - 1} lần",
                    message=(f"Trong một bước mà bắn {len(hits)} lần, vào lúc "
                             f"{stamps}. Nếu app có retry thì tắt "
                             "`event_presence.duplicate` trong YAML."),
                ))
                continue

            # LUON in so lan, ke ca 1 lan. Den day nghia la check ban trung
            # dang TAT nen tool khong tu ket luan duoc - nguoi doc phai tu doi
            # chieu voi so lan minh that su vao man do. Chi in so lan khi >1
            # thi mot dong "ban luc 17:45:05" khong noi duoc la da dem hay
            # chua, va nguoi doc khong biet co nen tin con so do khong.
            out.append(CheckResult(
                element=label, check="event_presence", verdict=Verdict.PASS,
                expected="event được bắn ra",
                actual=f"bắn {len(hits)} lần: {_gio(hits)}",
                message=("Event được bắn đúng ở bước này." if len(hits) == 1 else
                         f"Event có bắn, {len(hits)} lần trong phiên này — đúng "
                         "nếu bạn vào ra màn đó nhiều lần, còn nếu chỉ vào một "
                         "lần thì app đang bắn trùng."),
            ))

    return out


# Liet ke nhieu hon the nay thi mot dong bao cao thanh mot bai van.
MAX_STAMP = 3


def _gio(events) -> str:
    """Chuoi gio, cat bot khi qua dai."""
    stamps = [e.timestamp for e in events]
    if len(stamps) > MAX_STAMP:
        return ", ".join(stamps[:MAX_STAMP]) + f" (và {len(stamps) - MAX_STAMP} lần nữa)"
    return ", ".join(stamps)


def _ngoai_cua_so(name: str, session_events, expect: dict | None = None,
                  windows: tuple[Window, ...] = (), source: str = "") -> str:
    """Gio ma event ban NGOAI moi cua so, khi cua so cua no khong chua lan nao.

    Vi sao khong bao FAIL: moc do TESTER bam, con event do APP ban - tool khong
    biet ai truoc ai sau. Da gap that: `daily_checkin_screen_view` ban ngay luc
    app mo, tuc la TRUOC khi kip bam moc dau tien, va `cut()` bo moi event truoc
    moc dau -> bao "thieu event" cho mot event app ban dung. Cham khong danh dau
    thi cung app do PASS. Mot ket qua doi theo THU TU BAM NUT thi khong dung
    duoc, nen o day tra "chua ket luan" chu khong tra fail.

    Chi tinh lan ban KHONG nam trong cua so nao: lan ban nam trong cua so cua
    buoc khac la da duoc gan cho buoc do (vd `download` ban o Result thi buoc
    History van thieu - khong duoc coi la "ban lech moc"). Chi tinh event cua
    cung log phien (`source`), de log base khong cuu mot case chay lai.

    Lan ban mang param TRAI voi gia tri case doi hoi thi khong tinh: do la
    event cung ten cua luong KHAC, khong the la "lan ban lech moc" cua case
    nay. Do that 01/10 tren AIP922: case `picker_done` feature=video_edit bi
    treo "chua ket luan" chi vi `picker_done` feature=i2i_style o nhom khac.
    """
    want = expect or {}
    spans = [(w.start_ms, w.end_ms) for w in windows if w.source == source]
    ref = next((s for s, _ in spans if s is not None), None)
    hits = [e for e in session_events
            if e.name == name and getattr(e, "from_app", True)
            and getattr(e, "source", "") == source
            and not _trong_cua_so(e, spans, ref)
            and not _trai_ky_vong(e, want)]
    return f"{len(hits)} lần: {_gio(hits)}" if hits else ""


def _trong_cua_so(event, spans, ref) -> bool:
    stamp = to_ms(event.timestamp, ref)
    if stamp is None:
        return False
    return any(start is not None and stamp >= start
               and (end is None or stamp < end) for start, end in spans)


def _trai_ky_vong(event, want: dict) -> bool:
    """Event co param nao mang gia tri KHAC gia tri case doi hoi khong.
    Thieu param thi khong tinh la trai - chuyen thieu do check params noi."""
    params = getattr(event, "params", {}) or {}
    return any(key in params and params[key] != value
               for key, value in want.items())


def _label(name: str, window: Window, total: int) -> str:
    """Cung mot event test o nhieu buoc thi phai phan biet duoc trong report."""
    if total <= 1 or not window.note:
        return name
    return f"{name} ({window.note})"
