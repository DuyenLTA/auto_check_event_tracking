"""Doi chieu event voi bundle upload: bo event app khac, param that theo proto.

Dinh dang cat tu log that lingospeak (Pixel 7, 28/11), giu nguyen cau truc
`Uploading data` / `bundle {` / `event {` / `timestamp_millis`.
"""

from __future__ import annotations

from usv.fa_event_parse import parse_log

PKG = "lingospeak.english.learnlanguage.speak"
OTHER = "com.other.app"
P = "11-28 12:32:16.556 V/FA-SVC  (16069): "
# Gio log - epoch = 12 ms (upload_timestamp 36.544 <-> dong log 16.556).
UPLOAD_TS = 1795843936544


def logging_line(clock: str, name: str, body: str) -> str:
    return (f"11-28 {clock} V/FA-SVC  (16069): Logging event: origin=app,name={name},"
            f"params=Bundle[{{{body}}}]")


def bundle(app_id: str, events: list[tuple[str, int, list[tuple[str, str, str]]]]) -> str:
    lines = ["batch {", "  bundle {", "    protocol_version: 1", f"    app_id: {app_id}",
             "    app_version: 2.3.1", f"    upload_timestamp_millis: {UPLOAD_TS}",
             "    app_instance_id: 00000000000000000000000000000000"]
    for name, ts, params in events:
        lines += ["    event {", f"      name: {name}", f"      timestamp_millis: {ts}",
                  f"      corrected_timestamp_millis: {ts - 805}"]
        for key, kind, value in params:
            lines += ["      param {", f"        name: {key}",
                      f"        {kind}_value: {value}", "      }"]
        lines.append("    }")
    lines += ["  }", "}"]
    return "\n".join(P + line for line in lines)


def uploading(app_id: str) -> str:
    return P + f"Uploading data. app, uncompressed size, data: {app_id}, 2072, "


SYS = [("ga_event_origin(_o)", "string", "app")]
# 16.276 + 36.000 epoch offset: log 12:32:16.286 <-> proto ...936276
TS_A = 1795843936276
TS_B = 1795843936900


def test_foreign_app_event_dropped_and_tested_app_event_kept():
    log = "\n".join([
        logging_line("12:32:16.286", "level_up", "level=3, ga_event_origin(_o)=app"),
        logging_line("12:32:16.910", "level_up", "level=9, ga_event_origin(_o)=app"),
        uploading(PKG),
        bundle(PKG, [("level_up", TS_A, SYS + [("level", "int", "3")])]),
        uploading(OTHER),
        bundle(OTHER, [("level_up", TS_B, SYS + [("level", "int", "9")])]),
    ])
    events, _ = parse_log(log, PKG)
    assert [e.params["level"] for e in events] == ["3"]
    assert events[0].param_types == {"ga_event_origin": "string", "level": "int"}


def test_foreign_event_kept_when_package_unknown():
    log = "\n".join([
        logging_line("12:32:16.910", "level_up", "level=9, ga_event_origin(_o)=app"),
        bundle(OTHER, [("level_up", TS_B, SYS + [("level", "int", "9")])]),
    ])
    assert len(parse_log(log)[0]) == 1


def test_comma_key_in_string_value_graded_as_one_param_from_proto():
    log = "\n".join([
        logging_line("12:32:16.286", "ump_request_failed",
                     "ga_event_origin(_o)=app, error_msg=code=3, message=boom"),
        bundle(PKG, [("ump_request_failed", TS_A,
                      SYS + [("error_msg", "string", "code=3, message=boom")])]),
    ])
    events, _ = parse_log(log, PKG)
    assert events[0].params == {"error_msg": "code=3, message=boom"}
    assert events[0].param_types["error_msg"] == "string"


def test_split_kept_when_no_upload_exists():
    log = logging_line("12:32:16.286", "ump_request_failed",
                       "ga_event_origin(_o)=app, error_msg=code=3, message=boom")
    events, _ = parse_log(log, PKG)
    assert events[0].params == {"error_msg": "code=3", "message": "boom"}
    assert events[0].param_types == {} and not events[0].app_unknown


def test_event_outside_every_bundle_unchanged_and_flagged_when_foreign_exists():
    log = "\n".join([
        logging_line("12:35:00.000", "late_event", "x=1, ga_event_origin(_o)=app"),
        bundle(OTHER, [("other_event", TS_B, SYS)]),
    ])
    events, _ = parse_log(log, PKG)
    assert [e.name for e in events] == ["late_event"]
    assert events[0].params == {"x": "1"} and events[0].app_unknown


def test_unmatched_not_flagged_without_foreign_bundles():
    log = "\n".join([
        logging_line("12:35:00.000", "late_event", "x=1, ga_event_origin(_o)=app"),
        bundle(PKG, [("other_event", TS_B, SYS)]),
    ])
    assert not parse_log(log, PKG)[0][0].app_unknown


def test_same_name_far_in_time_not_confused_with_foreign_event():
    # Event cua app minh chua upload; app khac co event cung ten nhung 30s sau.
    log = "\n".join([
        logging_line("12:32:16.286", "screen_open", "ga_event_origin(_o)=app"),
        bundle(OTHER, [("screen_open", TS_A + 30_000, SYS)]),
    ])
    assert len(parse_log(log, PKG)[0]) == 1


def test_proto_without_timestamp_falls_back_to_name_and_order():
    proto = bundle(PKG, [("ump_request_failed", 0,
                          SYS + [("error_msg", "string", "code=3, message=boom")])])
    proto = "\n".join(l for l in proto.splitlines() if "timestamp_millis: 0" not in l
                      and "corrected_timestamp" not in l)
    log = "\n".join([
        logging_line("12:32:16.286", "ump_request_failed",
                     "ga_event_origin(_o)=app, error_msg=code=3, message=boom"), proto])
    assert parse_log(log, PKG)[0][0].params == {"error_msg": "code=3, message=boom"}
