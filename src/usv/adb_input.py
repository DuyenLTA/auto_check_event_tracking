"""Bam / quet / go chu tren may qua `adb shell input`.

Toa do luon la PIXEL VAT LY - dung y nguyen `bounds_px` cua DeviceNode, khong
doi sang dp. `uiautomator dump` va `input tap` cung mot he toa do.

Moi arg di rieng vao subprocess, va so duoc ep sang int truoc khi vao dong lenh.
"""

from __future__ import annotations

from .adb_logcat import _boc_nhay
from .adb_parsers import AdbError, check_serial

# Ten keyevent cho phep. Danh sach trang thay vi chuoi tuy y: ten keyevent di
# thang vao dong lenh, va vai keyevent (POWER, SLEEP) lam hong ca phien test.
KEYEVENTS = {
    "BACK": "KEYCODE_BACK",
    "HOME": "KEYCODE_HOME",
    "ENTER": "KEYCODE_ENTER",
    "TAB": "KEYCODE_TAB",
    "DEL": "KEYCODE_DEL",
    "ESCAPE": "KEYCODE_ESCAPE",
    "APP_SWITCH": "KEYCODE_APP_SWITCH",
}

MAX_COORD = 20000       # chan so vo ly do loi tinh toan
SWIPE_MS = 300


class InputMixin:
    """Doi hoi `self._run` cua AdbClient."""

    @staticmethod
    def _coord(value: float, name: str) -> int:
        number = int(round(value))
        if not 0 <= number <= MAX_COORD:
            raise AdbError(f"{name}={value!r} ngoài khoảng cho phép.")
        return number

    async def input_tap(self, serial: str, x: float, y: float) -> None:
        check_serial(serial)
        await self._run(
            "-s", serial, "shell", "input", "tap",
            str(self._coord(x, "x")), str(self._coord(y, "y")),
        )

    async def input_swipe(self, serial: str, x1: float, y1: float,
                          x2: float, y2: float, duration_ms: int = SWIPE_MS) -> None:
        check_serial(serial)
        millis = max(50, min(int(duration_ms), 5000))
        await self._run(
            "-s", serial, "shell", "input", "swipe",
            str(self._coord(x1, "x1")), str(self._coord(y1, "y1")),
            str(self._coord(x2, "x2")), str(self._coord(y2, "y2")), str(millis),
        )

    async def input_keyevent(self, serial: str, name: str) -> None:
        check_serial(serial)
        # Nhan ca "BACK" lan "KEYCODE_BACK": flows/README va `usv-record back`
        # deu viet dang co tien to, con bang tra thi khoa bang ten tran. Chenh
        # nhau mot tien to ma bao "khong duoc phep" thi nguoi doc di tim xem
        # minh go sai chu nao, trong khi ca hai deu la y dung.
        goi = name.strip().upper()
        key = KEYEVENTS.get(goi.removeprefix("KEYCODE_"))
        if key is None:
            raise AdbError(
                f"keyevent {name!r} không được phép. Chỉ nhận: "
                + ", ".join(sorted(KEYEVENTS)))
        await self._run("-s", serial, "shell", "input", "keyevent", key)

    async def set_network(self, serial: str, on: bool) -> None:
        """Bat/tat ca Wi-Fi lan data di dong. Cho ca test "mat mang luc dang
        gen" (spec AIP922 GEN-04). Tat mot cai thi may van con cai kia."""
        check_serial(serial)
        state = "enable" if on else "disable"
        for radio in ("wifi", "data"):
            await self._run("-s", serial, "shell", "svc", radio, state)

    async def input_text(self, serial: str, text: str) -> None:
        """Go chu. `input text` khong nhan khoang trang nen doi thanh %s."""
        check_serial(serial)
        if "'" in text or '"' in text:
            raise AdbError("Chuỗi gõ vào không được chứa dấu nháy.")
        # `adb shell` ghep cac arg thanh MOT dong lenh cho sh tren may: khong boc
        # nhay thi `;`, `&`, `|`, `$(...)` trong chu se chay nhu lenh that.
        await self._run(
            "-s", serial, "shell", "input", "text",
            _boc_nhay(text.replace(" ", "%s")))
