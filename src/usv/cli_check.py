"""Mot luot cham: spec + package -> lai may that theo flow -> cham -> report.

Cua vao dong lenh nam o `cli_main`; o day chi co viec dieu phoi.

Nguyen tac khong duoc pha: lai hut KHONG phai FAIL. Step chet, tien de khong
dat, chua co flow - tat ca ra NOT_TESTED kem ly do. Chi FAIL khi da lai toi man
ma event sai/thieu.
"""

from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from dataclasses import replace
from pathlib import Path

from . import cli_case_notes, cli_check_merge, event_check_runner, logcat_stream
from .adb_parsers import AdbError
from .cli_device import CliError, pick_serial
from .flow_yaml import Flow
from .check_config import ConfigError, load as load_config
from .density import ScreenMetrics
from .event_flow_run import expectations, run_flow
from .event_session import lay_mau_app
from .event_spec_models import SpecSheet
from .event_window import cut, with_after_events, with_delays, with_expectations
from .fa_event_parse import parse_log
from .report_event_html import build

VN = timezone(timedelta(hours=7))


def say(message: str) -> None:
    """Tien do -> stderr. stdout danh RIENG cho dong JSON."""
    print(message, file=sys.stderr, flush=True)


def doc_config():
    """Khong thay file config -> mac dinh, va NOI RA. Im lang thi nguoi doc
    tuong dang chay theo rule cua minh."""
    try:
        config = load_config()
    except ConfigError as exc:
        raise CliError(str(exc)) from exc
    return config


MAN_KHOA = ("Màn hình đang tắt/khoá — mọi thao tác sau đó bấm vào không khí. "
            "Mở khoá máy (và tắt chế độ tự khoá) rồi chạy lại.")


async def danh_thuc(adb, serial: str) -> None:
    """Danh thuc truoc khi chay. KHONG dat `svc power stayon usb`: do la doi
    cai dat may cua nguoi khac, va no o lai sau khi tool chay xong."""
    try:
        if not await adb.is_awake(serial):
            await adb.wake(serial)
            say("[máy] màn đang tắt — đã đánh thức")
    except AdbError:
        pass          # doc khong duoc thi cu chay, dung chan


async def ghi_chu_man_khoa(adb, serial: str, ket_qua) -> None:
    """Case hut ma man dang tat -> noi thang ly do.

    Khong noi thi bao cao chi ghi "khong thay element", va nguoi doc di soi
    selector trong khi loi that nam o cho may tu khoa man giua chung - moi case
    sau deu hut theo cung mot kieu.
    """
    try:
        if await adb.is_awake(serial):
            return
    except AdbError:
        return
    ket_qua.notes.append(MAN_KHOA)
    ket_qua.reason = f"{ket_qua.reason} — {MAN_KHOA}"


def khop(case, muon: tuple[str, ...], chinh_xac: bool = False) -> bool:
    """Case co nam trong `muon` khong.

    Go tay `--case`: tu khoa, khop chuoi con trong label hoac ten event.
    `chinh_xac`: dung nguyen nhan case - lan tu chay lai case hut di duong nay.
    Khop chuoi con o do la keo ca case da PASS co nhan chua nhan case hut
    ("tu Home" nam trong "bam tab tu Home") va de ket qua cu bang lan chay lai.
    """
    kim = [m.strip().casefold() for m in muon if m.strip()]
    if chinh_xac:
        return case.label.strip().casefold() in kim
    nhan = f"{case.label} {case.event}".casefold()
    return any(k in nhan for k in kim)


def chon_case(cases: tuple, muon: tuple[str, ...], chinh_xac: bool = False) -> tuple:
    """Loc case theo tu khoa (khop trong label hoac ten event, khong phan biet hoa).

    KEO THEO CASE TIEN DE: case dat `reset.relaunch: false` chay tiep tren man
    cua case ngay truoc no, nen chon mot minh no la chay tren man sai. Moi lan
    chon mot case nhu vay thi keo luon case truoc, lap cho toi case tu mo app.
    """
    if not muon:
        return cases
    giu = set()
    for i, case in enumerate(cases):
        if not khop(case, muon, chinh_xac):
            continue
        giu.add(i)
        j = i
        while j > 0 and not cases[j].reset.relaunch:
            j -= 1
            giu.add(j)
    return tuple(case for i, case in enumerate(cases) if i in giu)


async def check(*, spec: SpecSheet, package: str, flow: Flow | None, adb,
                out_dir: Path, serial: str = "", flows_path: str = "",
                chi_case: tuple[str, ...] = (),
                base: cli_check_merge.Base | None = None,
                khong_claude: bool = False, chinh_xac: bool = False) -> dict:
    """Chay ca luot cham. Tra payload de in JSON.

    `base`: stdout JSON cua luot day du truoc - chi dung voi `chi_case`. Ket qua
    luot le duoc gop vao do (xem cli_check_merge), report ra du moi event.
    `khong_claude`: khong co agent sua flow sau luot nay - event chua ra ket qua
    ghi la "can nguoi xem" thay vi "luot chua xong, cam publish".
    `chinh_xac`: `chi_case` la nhan case nguyen ven, khong phai tu khoa (xem `khop`).
    """
    if base is not None and not chi_case:
        raise CliError("--base chỉ dùng kèm --case: gộp lượt chạy lẻ vào lượt đầy đủ.")
    nhan_chon: set[str] = set()
    tat_ca_case = flow.cases if flow is not None else ()
    if not spec.ok:
        raise CliError("Spec chưa dùng được:\n  " + "\n  ".join(spec.errors))
    if flow is not None and not flow.ok:
        raise CliError("Flow chưa dùng được:\n  " + "\n  ".join(flow.errors))

    # Mot app co MOT file flow, nhung file do gom case cua nhieu SDK (widget,
    # daily checkin, rating...). Mot luot chi cham MOT spec, nen chi chay case
    # co event nam trong spec do.
    #
    # Chay ca case cua SDK khac khong chi ton vai phut: case lai that tren may,
    # bam nut that - dong popup, them widget, bam check-in - nen no doi luon
    # trang thai ma spec dang cham can toi. Nhieu man chi hien MOT LAN moi
    # ngay/moi session, mat la mat.
    if flow is not None:
        trong_spec = {event.name for event in spec.events}
        giu = tuple(case for case in flow.cases if case.event in trong_spec)
        if bo := len(flow.cases) - len(giu):
            say(f"[flow] bỏ {bo} case không thuộc spec này")
        if chi_case:
            chon = chon_case(giu, chi_case, chinh_xac)
            if not chon:
                raise CliError(
                    f"--case {', '.join(chi_case)} không khớp case nào. "
                    "Case có trong flow: "
                    + " | ".join(c.label for c in giu))
            if them := len(chon) - sum(1 for c in chon
                                       if khop(c, chi_case, chinh_xac)):
                say(f"[flow] kéo thêm {them} case tiền đề "
                    "(case sau chạy tiếp trên màn của case trước)")
            say(f"[flow] chạy {len(chon)}/{len(giu)} case theo --case")
            giu = chon
            nhan_chon = {c.label for c in chon if khop(c, chi_case, chinh_xac)}
        flow = replace(flow, cases=giu)

    config = doc_config()
    serial = await pick_serial(adb, serial)
    say(f"[máy] {serial}")
    try:
        (width, height), density = await adb.screen_metrics(serial)
    except AdbError as exc:
        raise CliError(str(exc)) from exc
    metrics = ScreenMetrics(width_px=width, height_px=height, density=density)

    # start() tu goi enable_fa TRUOC khi mo lai app - thu tu do la bat buoc,
    # setprop chi an tu lan app khoi dong sau no.
    #
    # Flow nao co step `launch` thi CHINH NO mo app, va mo SAU khi chen moc.
    # Mo them o day la mo TRUOC moc: event kieu "1 lan/session" ban o luot mo
    # nay thi no nam ngoai cua so, va case bao "khong ban" - FAIL oan. Ke ca
    # khong oan thi cung ton them mot luot splash ad cho moi lan mo.
    tu_mo = flow is not None and any(
        step.kind == "launch" for case in flow.cases for step in case.steps)
    try:
        recording = await logcat_stream.start(adb, serial, package,
                                              from_launch=not tu_mo)
    except AdbError as exc:
        raise CliError(str(exc)) from exc
    await lay_mau_app(adb, recording)

    ten_ban, ma_ban = await adb.package_version(serial, package)
    app_version = f"{ten_ban} ({ma_ban})" if ten_ban else ""
    if app_version:
        say(f"[app] {package} {app_version}")
    await danh_thuc(adb, serial)

    cases = []
    try:
        if flow is None or not flow.cases:
            say("[flow] chưa có case nào — chỉ ghi phiên, mọi event sẽ là chưa test")
        else:
            for order, case in enumerate(flow.cases, start=1):
                say(f"[case {order}/{len(flow.cases)}] {case.label}")
                cases.extend(await run_flow(adb, serial, metrics, package,
                                            recording, Flow(package=package,
                                                            cases=(case,))))
                trang_thai = cases[-1]
                if not trang_thai.ran:
                    await ghi_chu_man_khoa(adb, serial, trang_thai)
                    say(f"    -> {trang_thai.status}: {trang_thai.reason}")
    finally:
        await logcat_stream.stop(recording)
        # Case co buoc tat mang ma chet giua chung thi may bi bo lai khong co
        # mang - moi luot sau deu hong ma khong ai biet vi sao. Luon bat lai.
        if flow is not None and any(step.kind == "network" for case in flow.cases
                                    for step in case.steps):
            try:
                await adb.set_network(serial, True)
            except AdbError as exc:
                say(f"[mạng] không bật lại được Wi-Fi/data: {exc}")
    await lay_mau_app(adb, recording)

    log_text = recording.text()
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = f"report-{package}-{datetime.now(VN):%y%m%d-%H%M%S}"
    # Log phien cua RIENG luot nay - lam nguon cho `--base` cua lan chay le sau.
    log_file = (out_dir / f"{stem}.log").resolve()
    log_file.write_text(log_text, encoding="utf-8")
    events, markers = parse_log(log_text, package)
    windows = cut(events, markers)
    session = list(events)
    nguon = (cli_check_merge.Nguon(
        log=str(log_file), text="", nhan=frozenset(c.case.label for c in cases),
        fa_silent=recording.fa_silent, stream_died=recording.stream_died,
        app_seen=recording.app_seen),)
    if base is not None:
        cases, windows, session, so_moi, nguon = cli_check_merge.gop(
            base, cli_check_merge.case_base(base, tat_ca_case), cases, events,
            windows, nhan_chon, tat_ca_case, str(log_file),
            moi_fa_silent=recording.fa_silent,
            moi_stream_died=recording.stream_died,
            moi_app_seen=recording.app_seen, package=package)
        say(f"[gộp] {so_moi} case lấy kết quả lượt này, {len(cases) - so_moi} "
            "case giữ kết quả lượt base")
    # Case lai hut VAN chen moc (moc chen truoc khi chay step), nen van sinh
    # cua so. Giu lai thi event ban/khong ban trong cua so do bi cham that -
    # cham mot man chua bao gio lai toi.
    windows = with_expectations(cli_case_notes.drop_windows(windows, cases),
                                expectations(cases))
    windows = with_delays(windows, {c.case.label: c.case.max_delay_ms for c in cases
                                    if c.case.max_delay_ms is not None})
    windows = with_after_events(windows, {c.case.label: c.case.after_event
                                          for c in cases if c.case.after_event})
    if khong_moc := [w.note for w in windows if w.tap_ms is None]:
        say(f"[thời điểm] {len(khong_moc)} case không có mốc cú bấm, chỉ chấm có/không "
            f"bắn: {' | '.join(khong_moc[:5])}{' …' if len(khong_moc) > 5 else ''}")
    results, summary = event_check_runner.run(
        spec, windows, config,
        fa_silent=recording.fa_silent, stream_died=recording.stream_died,
        app_seen_running=recording.app_seen,
        session_events=tuple(e for e in session if e.from_app))
    results = cli_case_notes.annotate(results, cases, flows=flows_path,
                                      co_flow=flow is not None)
    # Dem LAI sau khi them: case lai hut phai vao ca bang lan con so `not_tested`.
    results = cli_case_notes.them_dong_lai_hut(results, cases)
    results, summary = event_check_runner.tong_hop(results)

    generated_at = datetime.now(VN).strftime("%d/%m/%Y %H:%M")
    html = build(spec, results, summary, package=package,
                 generated_at=generated_at, event_count=len(events),
                 fa_silent=recording.fa_silent, stream_died=recording.stream_died,
                 app_seen=recording.app_seen, foreground=recording.foreground,
                 checked_package=recording.checked_package or package,
                 near_edge=tuple(dict.fromkeys(n for w in windows
                                               for n in w.near_edge)),
                 app_version=app_version, khong_claude=khong_claude)
    report = out_dir / f"{stem}.html"
    report.write_text(html, encoding="utf-8")
    say(f"[report] {report}")

    return {
        "report": str(report), "generated_at": generated_at,
        "package": package, "serial": serial,
        "metrics": f"{width}x{height}@{density}",
        "app_version": app_version,
        "pass": summary.passed, "fail": summary.failed,
        "not_tested": summary.not_tested,
        "not_verifiable": summary.not_verifiable, "extra": summary.extra,
        "spec_event_count": len(spec.events),
        "event_count": len(events),
        "fa_silent": recording.fa_silent, "stream_died": recording.stream_died,
        "khong_claude": khong_claude,
        "cases": [c.payload() for c in cases],
        "sources": cli_check_merge.sources(nguon),
        "results": [r.payload() for r in results],
    }
