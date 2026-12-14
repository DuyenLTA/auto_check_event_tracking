"""Client adb bat dong bo: liet ke device/package, doc kich thuoc man hinh,
dump cay UI, chup screenshot.

KHONG dung shell=True o bat ky dau - moi arg di rieng vao asyncio subprocess.
Ten package/serial deu qua check_package/check_serial truoc khi vao dong lenh
(xem docstring adb_parsers).
"""

from __future__ import annotations

import asyncio
import logging
import re

from .adb_appdata import AppDataMixin
from .adb_input import InputMixin
from .adb_logcat import LogcatMixin, _boc_nhay
from .adb_foreground_parse import parse_current_focus, parse_top_activity
from .adb_parsers import (
    AdbError, AdbTransportError, Device, check_package, check_serial, find_adb,
    parse_devices, parse_package_version, parse_packages, parse_wm_density,
    parse_wm_size,
)

log = logging.getLogger(__name__)

CMD_TIMEOUT = 8.0
DUMP_IDLE_RETRY = 4
DUMP_IDLE_WAIT = 2.0
# uiautomator dump tren may cham co the mat vai giay - cho lau hon lenh thuong.
DUMP_TIMEOUT = 30.0
# Screenshot 1080x2280 PNG ~ 1MB; de rong cho may cham.
SCREENCAP_TIMEOUT = 40.0

# Dau hieu adb mat ket noi -> AdbTransportError chu khong phai loi nghiep vu.
_TRANSPORT_HINTS = (
    "device not found", "device offline", "no devices", "device unauthorized",
    "protocol fault", "connection reset", "daemon not running",
)


# action: android.intent.action.VIEW; component: pkg/.Activity hoac pkg/pkg.Outer$Inner
_INTENT_ACTION = re.compile(r"[A-Za-z0-9_.]{1,200}")
_INTENT_COMPONENT = re.compile(r"[A-Za-z0-9_.]{1,200}/[A-Za-z0-9_.$]{1,200}")


class AdbClient(LogcatMixin, InputMixin, AppDataMixin):
    def __init__(self, adb_path: str | None = None) -> None:
        self.adb = find_adb(adb_path)

    async def _run(
        self, *args: str, timeout: float | None = None
    ) -> tuple[str, str, int]:
        """Tra (stdout, stderr, returncode). KHONG raise khi returncode != 0 -
        nguoi goi tu quyet dinh, vi nhieu lenh 'that bai' la binh thuong.

        Doc CMD_TIMEOUT luc GOI chu khong lam default cua tham so, de test doi
        duoc ma khong phai cho that.
        """
        timeout = CMD_TIMEOUT if timeout is None else timeout
        try:
            proc = await asyncio.create_subprocess_exec(
                self.adb, *args,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
        except OSError as exc:
            raise AdbError(f"Không chạy được adb ({self.adb}): {exc}") from exc

        try:
            out, err = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        except asyncio.TimeoutError as exc:
            proc.kill()
            await proc.wait()
            raise AdbError(f"adb {' '.join(args)} qua {timeout:g}s không trả về.") from exc

        stderr = err.decode("utf-8", "replace")
        self._raise_if_transport(stderr)
        return out.decode("utf-8", "replace"), stderr, proc.returncode or 0

    async def _run_binary(self, *args: str, timeout: float) -> bytes:
        """Nhu _run nhung giu stdout dang bytes - dung cho screencap PNG."""
        try:
            proc = await asyncio.create_subprocess_exec(
                self.adb, *args,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
        except OSError as exc:
            raise AdbError(f"Không chạy được adb ({self.adb}): {exc}") from exc

        try:
            out, err = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        except asyncio.TimeoutError as exc:
            proc.kill()
            await proc.wait()
            raise AdbError(f"adb {' '.join(args)} qua {timeout:g}s không trả về.") from exc

        self._raise_if_transport(err.decode("utf-8", "replace"))
        return out

    @staticmethod
    def _raise_if_transport(stderr: str) -> None:
        low = stderr.lower()
        for hint in _TRANSPORT_HINTS:
            if hint in low:
                raise AdbTransportError(
                    f"Mất kết nối với device: {stderr.strip()}\n"
                    "Kiểm tra cáp USB, bật lại USB debugging, hoặc bấm Allow trên máy."
                )

    # --- API nghiep vu --------------------------------------------------------

    async def devices(self) -> list[Device]:
        out, _, _ = await self._run("devices", "-l")
        return parse_devices(out)

    async def packages(self, serial: str) -> list[str]:
        """Chi liet ke app cai them (-3), khong lay app he thong."""
        check_serial(serial)
        out, _, _ = await self._run("-s", serial, "shell", "pm", "list", "packages", "-3")
        return parse_packages(out)

    async def screen_metrics(self, serial: str) -> tuple[tuple[int, int], int]:
        """Tra ((rong_px, cao_px), density). Raise neu khong doc duoc - moi phep
        doi px<->dp phia sau deu dua vao 2 so nay, doan bua la sai het report."""
        check_serial(serial)
        size_out, _, _ = await self._run("-s", serial, "shell", "wm", "size")
        density_out, _, _ = await self._run("-s", serial, "shell", "wm", "density")
        size = parse_wm_size(size_out)
        density = parse_wm_density(density_out)
        if size is None or density is None:
            raise AdbError(
                "Không đọc được kích thước/density màn hình.\n"
                f"  wm size    -> {size_out.strip()!r}\n"
                f"  wm density -> {density_out.strip()!r}"
            )
        return size, density

    async def package_version(self, serial: str, package: str) -> tuple[str, str]:
        """(versionName, versionCode) cua ban DANG CAI tren may.

        Report phai ghi ra: doi chat voi dev ma khong noi duoc da check ban nao
        thi moi ket luan deu tra lai duoc bang "ban do cu roi".

        Doc khong duoc -> ('', ''), khong raise: thieu mot dong trong report
        khong phai ly do de bo ca luot cham.
        """
        check_serial(serial)
        check_package(package)
        try:
            out, _, _ = await self._run("-s", serial, "shell", "dumpsys",
                                        "package", package)
        except AdbError:
            return ("", "")
        return parse_package_version(out)

    async def current_focus(self, serial: str) -> str | None:
        """Package (hoac ten window) dang giu focus. None neu khong doc duoc."""
        check_serial(serial)
        out, _, _ = await self._run("-s", serial, "shell", "dumpsys", "window")
        return parse_current_focus(out)

    async def top_activity(self, serial: str) -> str | None:
        """'pkg/Activity' dang o truoc, hoac None neu khong doc duoc."""
        check_serial(serial)
        out, _, _ = await self._run(
            "-s", serial, "shell", "dumpsys", "activity", "activities")
        return parse_top_activity(out)

    async def is_awake(self, serial: str) -> bool:
        """False khi man hinh dang tat/doze - luc do screencap ra anh den."""
        check_serial(serial)
        out, _, _ = await self._run("-s", serial, "shell", "dumpsys", "power")
        for line in out.splitlines():
            if "mWakefulness=" in line:
                return "Awake" in line
        return True  # khong doc duoc thi cho di, dung chan tester

    async def wake(self, serial: str) -> None:
        check_serial(serial)
        await self._run("-s", serial, "shell", "input", "keyevent", "KEYCODE_WAKEUP")

    async def dump_ui(self, serial: str) -> str:
        """`uiautomator dump` roi doc file ve. Tra noi dung XML.

        Doc bang `cat` thay vi `adb pull` de khong phai tao file tam tren host.
        """
        check_serial(serial)
        remote = "/sdcard/usv-dump.xml"
        # "could not get idle state": man dang chay animation lien tuc (rewarded
        # ad, thanh Before/After tu chay o Result template) - vai giay sau la
        # dump duoc. Do that 05/10: mot lan loi nay lam hut ca chuoi case Result.
        for lan in range(DUMP_IDLE_RETRY):
            out, err, _ = await self._run(
                "-s", serial, "shell", "uiautomator", "dump", remote, timeout=DUMP_TIMEOUT
            )
            if "idle state" not in (out + err).lower() or lan == DUMP_IDLE_RETRY - 1:
                break
            await asyncio.sleep(DUMP_IDLE_WAIT)
        if "dumped to" not in out.lower() and "dumped to" not in err.lower():
            raise AdbError(
                "uiautomator dump không thành công.\n"
                f"  stdout: {out.strip()!r}\n  stderr: {err.strip()!r}\n"
                "Thường do màn hình đang tắt, hoặc đang ở màn hình không cho dump."
            )
        xml, _, _ = await self._run("-s", serial, "shell", "cat", remote, timeout=DUMP_TIMEOUT)
        if "<hierarchy" not in xml:
            raise AdbError("Đọc được file dump nhưng không phải XML hierarchy.")
        return xml

    async def screencap_raw(self, serial: str) -> bytes:
        """Framebuffer THO (khong `-p`): header + RGBA_8888.

        Dung de thu nho ma khong phai giai ma PNG - xem png_nho. Tren Pixel 7
        ban PNG la 3.0 MB/tam, giu nguyen co thi hai tam da cham tran artifact.
        """
        check_serial(serial)
        return await self._run_binary(
            "-s", serial, "exec-out", "screencap", timeout=SCREENCAP_TIMEOUT)

    async def screencap(self, serial: str) -> bytes:
        """PNG bytes. `exec-out` de khong bi CRLF lam hong binary."""
        check_serial(serial)
        png = await self._run_binary(
            "-s", serial, "exec-out", "screencap", "-p", timeout=SCREENCAP_TIMEOUT
        )
        if not png.startswith(b"\x89PNG"):
            raise AdbError("screencap không trả về PNG hợp lệ.")
        return png

    async def start_intent(self, serial: str, action: str,
                           component: str = "") -> None:
        """Mo mot man bang intent. Duong DUY NHAT toi vai man trong app.

        Man Rating o app shortcut la vi du: nhan giu icon tren launcher moi toi
        duoc, khong co nut nao trong app dan sang. `cmd shortcut` tren may chi
        co `reset-throttling`, khong co `start`, nen phai goi thang intent ma
        shortcut do khai (doc bang `dumpsys shortcut`).

        Khong dung shell=True o phia host, nhung phia may `adb shell` van ghep
        arg thanh mot dong lenh - nen validate va boc nhay.
        """
        check_serial(serial)
        if not action.strip():
            raise AdbError("Intent phải có `action`.")
        action, component = action.strip(), component.strip()
        if not _INTENT_ACTION.fullmatch(action):
            raise AdbError(f"Intent `action` không hợp lệ: {action!r}")
        if component and not _INTENT_COMPONENT.fullmatch(component):
            raise AdbError(f"Intent `component` không hợp lệ: {component!r}")
        # Kiem mau da chan ky tu la; van boc nhay vi `adb shell` ghep arg thanh
        # mot dong lenh cho sh tren may.
        args = ["-s", serial, "shell", "am", "start", "-a", _boc_nhay(action)]
        if component:
            args += ["-n", _boc_nhay(component)]
        out, err, _ = await self._run(*args)
        loi = f"{out}\n{err}"
        # `am start` in loi ra stdout nhung van tra exit code 0 - giong monkey.
        if "Error:" in loi or "Exception" in loi:
            raise AdbError(
                f"Mở intent {action!r} thất bại: {loi.strip().splitlines()[-1]}")

    async def launch(self, serial: str, package: str) -> None:
        """Mo app. Chi dung khi tester bam nut - tool KHONG tu dieu huong flow.

        PHAI doc stdout: `monkey` in "No activities found to run" nhung tra
        EXIT CODE 0, nen chi xem returncode thi mo app that bai trong im lang -
        roi phien ghi bat log cua app dang mo san va bao cao gan event cua no
        cho app dang test.
        """
        check_serial(serial)
        check_package(package)
        out, err, _ = await self._run(
            "-s", serial, "shell", "monkey", "-p", package,
            "-c", "android.intent.category.LAUNCHER", "1",
        )
        if "No activities found to run" in (out + err):
            raise AdbError(
                f"Không mở được {package}: máy báo không có màn nào để mở. "
                "App chưa cài, hoặc không có launcher activity.")
