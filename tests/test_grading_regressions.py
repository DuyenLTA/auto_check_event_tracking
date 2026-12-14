"""Hoi quy cham diem: moi test o day khoa mot loi lam verdict sai THAM LANG."""

from __future__ import annotations

import asyncio
import tempfile
from pathlib import Path

import pytest

from usv import event_check_runner, event_shot
from usv.adb_parsers import AdbError
from usv.check_config import load as load_config
from usv.check_models import Verdict
from usv.confluence_table import tables_of
from usv.event_clock import to_ms
from usv.event_recording import Recording
from usv.event_spec_parse import parse_paste, parse_rows
from usv.event_window import cut, cut_log, mark_label
from usv.fa_event_parse import parse_line, parse_log, parse_params
from usv.adb_client import AdbClient
from test_adb_input_appdata import FakeRunner

CONFIG = load_config()
HEADER = "\t".join(["Screen Name", "Event_Name", "Triggered", "Params",
                    "Param Description", "Value Type", "Value",
                    "Value Description"])


def svc(stamp: str, name: str, params: str = "", day: str = "09-10") -> str:
    body = f"{params}, ga_event_origin(_o)=app" if params else "ga_event_origin(_o)=app"
    return (f"{day} {stamp} V/FA-SVC  ( 9320): Logging event: origin=app,"
            f"name={name},params=Bundle[{{{body}}}]")


def mark(stamp: str, event: str, note: str, day: str = "09-10") -> str:
    return f"{day} {stamp} I/USV_MARK( 999): {mark_label(event, note)}"


def grade(spec_text: str, log_text: str):
    spec = parse_paste(spec_text)
    assert spec.errors == (), spec.errors
    events, markers = parse_log(log_text)
    return event_check_runner.run(
        spec, cut(events, markers), CONFIG,
        session_events=tuple(e for e in events if e.from_app))[0]


def pick(results, check: str, prefix: str):
    return [r for r in results if r.check == check and r.element.startswith(prefix)]


def row(*cells: str) -> str:
    return "\t".join(cells)


# --- event o buoc khac khong cuu buoc thieu ---

def test_event_ban_o_buoc_khac_thi_buoc_nay_van_thieu():
    spec = HEADER + "\n" + row("Result", "download", "Khi tai", "", "", "", "", "")
    log = "\n".join([
        mark("10:00:01.000", "download", "Result"),
        svc("10:00:02.000", "download"),
        mark("10:00:05.000", "download", "History"),
        svc("10:00:06.000", "other_event"),
    ])
    rows = {r.element: r for r in pick(grade(spec, log), "event_presence", "download")}
    assert rows["download (Result)"].verdict is Verdict.PASS
    assert rows["download (History)"].verdict is Verdict.FAIL_MISSING


def test_ban_ngoai_moi_cua_so_van_chua_ket_luan():
    spec = HEADER + "\n" + row("Result", "download", "Khi tai", "", "", "", "", "")
    log = "\n".join([
        svc("10:00:00.500", "download"),
        mark("10:00:01.000", "download", "Result"),
        svc("10:00:02.000", "other_event"),
    ])
    assert pick(grade(spec, log), "event_presence",
                "download")[0].verdict is Verdict.NOT_VERIFIABLE


def test_log_base_khong_cuu_case_chay_lai():
    from usv.cli_check_merge import Base, Nguon, gop
    from usv.event_flow_models import FlowCase
    from usv.event_flow_run import CaseResult

    a = FlowCase(event="download", name="Result")
    base_text = "\n".join([svc("10:00:00.500", "download"),
                           mark("10:00:01.000", "download", a.label),
                           svc("10:00:02.000", "other_event")])
    moi_text = "\n".join([mark("11:00:01.000", "download", a.label),
                          svc("11:00:02.000", "other_event")])
    base = Base(payload={}, nguon=(Nguon(log="base.log", text=base_text,
                                         nhan=frozenset({a.label})),))
    moi_events, moi_markers = parse_log(moi_text)
    _, windows, session, _, _ = gop(
        base, [CaseResult(case=a)], [CaseResult(case=a)], moi_events,
        cut(moi_events, moi_markers), {a.label}, (a,), "moi.log")
    spec = parse_paste(HEADER + "\n" + row("R", "download", "t", "", "", "", "", ""))
    results, _ = event_check_runner.run(spec, windows, CONFIG,
                                        session_events=tuple(session))
    assert pick(results, "event_presence",
                "download")[0].verdict is Verdict.FAIL_MISSING


# --- dedupe ---

def test_hai_lan_ban_cung_mili_giay_deu_duoc_giu():
    events, _ = parse_log("\n".join([svc("10:00:01.000", "a"), svc("10:00:01.000", "a")]))
    assert [e.name for e in events] == ["a", "a"]


FE = "09-10 10:00:01.900 D/FA ( 1): Logging event (FE): a, Bundle[{x=1}]"


def test_dong_FE_bi_bo_khi_co_dong_FA_SVC_tuong_ung():
    events, _ = parse_log("\n".join([svc("10:00:01.000", "a", "x=1"), FE]))
    assert len(events) == 1 and not events[0].via_fe


def test_dong_FE_xa_gio_hoac_khac_param_van_giu():
    log = "\n".join([svc("10:00:01.000", "a", "x=2"), FE,
                     svc("10:00:09.000", "b", "x=1"),
                     FE.replace(": a,", ": b,")])
    assert len(parse_log(log)[0]) == 4


def test_chi_co_dong_FE_thi_giu_het():
    assert [e.name for e in parse_log(FE)[0]] == ["a"]


# --- cung ten event khac man ---

def test_cung_ten_event_o_hai_man_cham_theo_hang_khop_va_khong_in_lap():
    spec = HEADER + "\n" + "\n".join([
        row("Result", "download", "t1", "media", "", "String", "image", ""),
        row("History", "download", "t2", "media", "", "String", "video", ""),
    ])
    log = "\n".join([mark("10:00:01.000", "download", "History"),
                     svc("10:00:02.000", "download", "media=video")])
    results = grade(spec, log)
    assert len(pick(results, "event_presence", "download")) == 1
    assert [r.verdict for r in pick(results, "event_params",
                                    "download.media")] == [Verdict.PASS]


# --- rowspan cap param ---

def test_o_gop_value_type_chay_xuong_param_ke_tiep():
    html = ("<table><tr><td>Screen Name</td><td>Event_Name</td><td>Triggered</td>"
            "<td>Params</td><td>Param Description</td><td>Value Type</td>"
            "<td>Value</td><td>Value Description</td></tr>"
            "<tr><td>S</td><td>ev</td><td>t</td><td>p1</td><td></td>"
            "<td rowspan=\"2\">Number</td><td rowspan=\"2\">1, 2</td><td></td></tr>"
            "<tr><td>S</td><td>ev</td><td>t</td><td>p2</td><td></td><td></td></tr>"
            "</table>")
    grid = tables_of(html)[0]
    assert grid[2][5:7] == ["Number", "1, 2"]
    sheet = parse_rows(grid)
    assert sheet.errors == ()
    p2 = sheet.events[0].param("p2")
    assert p2.value_type == "Number" and p2.allowed == ("1", "2")


def test_o_gop_cot_event_van_de_rong():
    html = ("<table><tr><td>Screen Name</td><td>Event_Name</td><td>Params</td>"
            "<td>Value Type</td></tr>"
            "<tr><td rowspan=\"2\">S</td><td rowspan=\"2\">ev</td><td>p</td><td>x</td></tr>"
            "<tr><td>q</td><td>y</td></tr></table>")
    assert tables_of(html)[0][2][:2] == ["", ""]


# --- moi lan ban trong buoc ---

def test_lan_ban_thu_hai_sai_param_van_bi_bat():
    spec = HEADER + "\n" + row("R", "ev", "t", "p", "", "String", "ok", "")
    log = "\n".join([mark("10:00:01.000", "ev", "R"),
                     svc("10:00:02.000", "ev", "p=ok"),
                     svc("10:00:03.000", "ev", "p=bad")])
    rows = pick(grade(spec, log), "event_params", "ev.p")
    assert [r.verdict for r in rows] == [Verdict.FAIL_VALUE]
    assert "lần bắn thứ 2/2" in rows[0].message and "10:00:03.000" in rows[0].message


# --- tach param ---

def test_param_long_bundle_khong_bi_tach():
    assert parse_params("items=[Bundle[{a=1, b=2}]], n=3") == {
        "items": "[Bundle[{a=1, b=2}]]", "n": "3"}


def test_gia_tri_co_dau_phay_nhung_khong_co_key_giu_nguyen():
    assert parse_params("msg=a, b, c, code=3") == {"msg": "a, b, c", "code": "3"}


# --- ten event dong FE bi cat ---

def test_dong_FE_bi_cat_lay_dung_ten_event():
    event = parse_line("09-10 10:00:01.000 D/FA ( 1): Logging event (FE): ad_click, "
                       "Bundle[{placement_name=home, x")
    assert event.truncated and event.name == "ad_click"


# --- qua nam ---

def test_to_ms_qua_giao_thua_giu_dung_thu_tu():
    cu = to_ms("12-31 23:59:59.000")
    moi = to_ms("01-01 00:00:01.000", ref=cu)
    assert moi - cu == pytest.approx(2000.0)


def test_cua_so_qua_giao_thua_chua_dung_event():
    log = "\n".join([
        mark("23:59:50.000", "a", "A", day="12-31"),
        svc("23:59:55.000", "a", day="12-31"),
        mark("00:00:05.000", "b", "B", day="01-01"),
        svc("00:00:06.000", "b", day="01-01"),
    ])
    assert [len(w.named(w.spec_event)) for w in cut_log(log)] == [1, 1]


# --- co theo tung nguon ---

def test_co_cua_luot_moi_khong_lan_sang_case_cua_base():
    from usv.cli_check_merge import Base, Nguon, gop
    from usv.event_flow_models import FlowCase
    from usv.event_flow_run import CaseResult

    a, b = FlowCase(event="ev", name="A"), FlowCase(event="ev", name="B")
    base_text = "\n".join([mark("10:00:01.000", "ev", b.label),
                           svc("10:00:02.000", "ev")])
    base = Base(payload={}, nguon=(Nguon(log="base.log", text=base_text,
                                         nhan=frozenset({b.label})),))
    me, mm = parse_log(mark("11:00:01.000", "ev", a.label))
    _, windows, session, _, _ = gop(
        base, [CaseResult(case=b)], [CaseResult(case=a)], me, cut(me, mm),
        {a.label}, (a, b), "moi.log", moi_stream_died=True, moi_app_seen=False)
    spec = parse_paste(HEADER + "\n" + row("S", "ev", "t", "", "", "", "", ""))
    results, _ = event_check_runner.run(spec, windows, CONFIG, stream_died=True,
                                        app_seen_running=False,
                                        session_events=tuple(session))
    rows = {r.element: r for r in pick(results, "event_presence", "ev")}
    assert rows["ev (B)"].verdict is Verdict.PASS
    assert rows["ev (A)"].verdict is Verdict.NOT_VERIFIABLE


# --- shell tren may ---

class FakeClient(AdbClient):
    def __init__(self) -> None:
        self.calls: list[tuple[str, ...]] = []

    async def _run(self, *args, timeout=None):
        self.calls.append(args)
        return "", "", 0


def test_go_chu_duoc_boc_nhay():
    fake = FakeRunner()
    asyncio.run(fake.input_text("S1", "a; reboot $(id)"))
    assert fake.calls[0][-1] == "'a;%sreboot%s$(id)'"


@pytest.mark.parametrize("action,component", [
    ("x; reboot", ""), ("a.b.C", "p/.A; reboot"), ("a b", ""), ("a.b.C", "no-slash"),
])
def test_intent_khong_hop_le_bi_tu_choi(action, component):
    with pytest.raises(AdbError):
        asyncio.run(FakeClient().start_intent("S1", action, component))


def test_intent_hop_le_duoc_boc_nhay():
    fake = FakeClient()
    asyncio.run(fake.start_intent("S1", "a.b.ACTION", "p.q/p.q.Out$In"))
    assert "'a.b.ACTION'" in fake.calls[0] and "'p.q/p.q.Out$In'" in fake.calls[0]


# --- task chup anh ---

def test_task_chup_duoc_giu_tham_chieu_roi_tu_don():
    class Client:
        async def is_awake(self, serial):
            return True

        async def screencap(self, serial):
            return b"\x89PNG" + b"x" * 64

    async def main(tmp):
        rec = Recording(serial="S", package="p", client=Client(), shot_dir=str(tmp),
                        watch_events=frozenset({"ev"}))
        line = ("09-15 09:50:29.110 29299 28327 V FA-SVC  : Logging event: "
                "origin=app,name=ev,params=Bundle[{ga_screen_class(_sc)=M}]")
        await event_shot.chup_neu_can(rec.client, rec, line)
        assert len(event_shot._BACKGROUND_TASKS) == 1
        await asyncio.gather(*event_shot._BACKGROUND_TASKS)
        await asyncio.sleep(0)
        assert not event_shot._BACKGROUND_TASKS

    with tempfile.TemporaryDirectory() as tmp:
        asyncio.run(main(Path(tmp)))
