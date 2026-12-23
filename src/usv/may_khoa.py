"""Khoa may giu SUOT mot luot check, dung chung file khoa voi rc-check (`<repo rc-check>/out/.may-<serial>.lock`).

Cung cach khoa voi `rcr.bot_hang_doi` (khoa cua he dieu hanh: msvcrt tren Windows, flock noi khac; process chet la khoa
tu nha). Chi chan duoc process nao TU xin khoa, nen check-event phai giu khoa trong ca luot (reset app, sua Remote Config,
doc logcat) chu khong chi luc goi `rcr-sub ve-home`. May dang co luot khac -> nem BlockingIOError ngay, khong cho.

`RCR_GIU_MAY=<serial>` bao tien trinh con (`rcr-sub`) la cha da giu khoa may nay, khong khoa lai (khoa lai se tu chan).
"""

from __future__ import annotations

import os
from contextlib import contextmanager
from pathlib import Path

ENV_CHA_GIU = "RCR_GIU_MAY"          # trung ten voi rcr.bot_hang_doi.ENV_CHA_GIU


def khoa_may(out_dir: Path, serial: str) -> Path:
    return Path(out_dir) / f".may-{serial}.lock"


def _khoa_file(fd: int) -> bool:
    try:
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def _mo_khoa_file(fd: int) -> None:
    if os.name == "nt":
        import msvcrt
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
    else:
        import fcntl
        fcntl.flock(fd, fcntl.LOCK_UN)


@contextmanager
def giu_may(path: Path):
    """Giu khoa trong khoi `with`; may dang co luot khac -> BlockingIOError, khong cho."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_RDWR | os.O_CREAT)
    try:
        if not _khoa_file(fd):
            raise BlockingIOError(f"máy đang có lượt khác giữ {path.name}")
        try:
            yield
        finally:
            _mo_khoa_file(fd)
    finally:
        os.close(fd)


def thu_muc_khoa(out_rieng: Path) -> Path:
    """Thu muc chua khoa: `out/` cua repo rc-check (env RC_CHECK_REPO, hoac ~/Desktop|~ /check_remote_config) de hai tool
    cung thay mot file khoa. Khong thay repo rc-check -> `out_rieng` (chi khoa duoc giua cac luot check-event)."""
    goc = [Path(os.environ["RC_CHECK_REPO"])] if os.environ.get("RC_CHECK_REPO") else []
    goc += [Path.home() / "Desktop" / "check_remote_config", Path.home() / "check_remote_config"]
    for g in goc:
        if (g / "out").is_dir():
            return g / "out"
    return Path(out_rieng)


@contextmanager
def giu_may_ca_luot(serial: str, out_rieng: Path):
    """Giu khoa may `serial` cho ca luot va bao tien trinh con qua env. Dung ngay khi may dang ban (BlockingIOError)."""
    with giu_may(khoa_may(thu_muc_khoa(out_rieng), serial)):
        cu = os.environ.get(ENV_CHA_GIU)
        os.environ[ENV_CHA_GIU] = serial
        try:
            yield
        finally:
            if cu is None:
                os.environ.pop(ENV_CHA_GIU, None)
            else:
                os.environ[ENV_CHA_GIU] = cu
