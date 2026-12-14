"""Gio trong logcat -> mili-giay, co xu ly qua nam.

Dong logcat chi co `MM-DD hh:mm:ss.mmm`, khong co nam. Ta chi can HIEU giua hai
moc trong cung mot phien ghi (vai phut), nhung phien ghi qua dem giao thua
(31/12 -> 01/01) thi gio cua ngay moi nho hon gio cu va thu tu bi dao.
"""

from __future__ import annotations

import re

_TS = re.compile(r"^(\d{2})-(\d{2}) (\d{2}):(\d{2}):(\d{2})\.(\d{3})$")
# Do dai mot "nam" theo dung cong thuc ben duoi (moi thang tinh 31 ngay).
YEAR_MS = 12 * 31 * 24 * 3600 * 1000.0


def to_ms(timestamp: str, ref: float | None = None) -> float | None:
    """'09-08 15:40:26.202' -> mili-giay trong nam. So sanh va tru duoc.

    Khong dung datetime: log khong co nam. `ref` la mot moc khac CUNG phien ghi
    (vd moc dau tien): neu gio nay lech `ref` hon nua nam thi no thuoc nam ke
    ben (qua giao thua), cong/tru mot nam de hai gio so sanh duoc voi nhau.
    """
    match = _TS.match((timestamp or "").strip())
    if not match:
        return None
    month, day, hour, minute, second, milli = (int(g) for g in match.groups())
    value = ((((month * 31 + day) * 24 + hour) * 60 + minute) * 60 + second) * 1000.0 + milli
    if ref is not None:
        if value - ref < -YEAR_MS / 2:
            value += YEAR_MS
        elif value - ref > YEAR_MS / 2:
            value -= YEAR_MS
    return value
