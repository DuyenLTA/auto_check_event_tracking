"""Khoa may cua check-event: giu SUOT luot, dung chung file khoa voi rc-check (out/.may-<serial>.lock)."""

from __future__ import annotations

import os

import pytest

from usv import may_khoa as mk


@pytest.fixture(autouse=True)
def _khoa_trong_tmp(tmp_path, monkeypatch):
    monkeypatch.setattr(mk, "thu_muc_khoa", lambda own: tmp_path)


def test_giu_suot_khoi_with_va_nha_khi_xong(tmp_path):
    with mk.giu_may_ca_luot("S1", tmp_path):
        with pytest.raises(BlockingIOError):
            with mk.giu_may(mk.khoa_may(tmp_path, "S1")):          # process khac xin cung khoa -> bi tu choi
                pass
        with mk.giu_may(mk.khoa_may(tmp_path, "S2")):              # may khac khong bi chan
            pass
    with mk.giu_may(mk.khoa_may(tmp_path, "S1")):                  # xong luot -> nha
        pass


def test_nha_khoa_ca_khi_luot_nem_loi(tmp_path):
    with pytest.raises(RuntimeError):
        with mk.giu_may_ca_luot("S1", tmp_path):
            raise RuntimeError("luot hong")
    with mk.giu_may(mk.khoa_may(tmp_path, "S1")):
        pass


def test_bao_tien_trinh_con_qua_env_de_rcr_sub_khong_tu_chan(tmp_path, monkeypatch):
    monkeypatch.delenv(mk.ENV_CHA_GIU, raising=False)
    with mk.giu_may_ca_luot("S1", tmp_path):
        assert os.environ[mk.ENV_CHA_GIU] == "S1"
    assert mk.ENV_CHA_GIU not in os.environ


def test_may_dang_ban_thi_nem_ngay_khong_cho(tmp_path):
    with mk.giu_may(mk.khoa_may(tmp_path, "S1")):
        with pytest.raises(BlockingIOError):
            with mk.giu_may_ca_luot("S1", tmp_path):
                pass


def test_thu_muc_khoa_la_out_cua_repo_rc_check(tmp_path, monkeypatch):
    monkeypatch.undo()
    repo = tmp_path / "rc"
    (repo / "out").mkdir(parents=True)
    monkeypatch.setenv("RC_CHECK_REPO", str(repo))
    assert mk.thu_muc_khoa(tmp_path / "own") == repo / "out"


def test_khong_thay_repo_rc_check_thi_khoa_trong_out_cua_minh(tmp_path, monkeypatch):
    monkeypatch.undo()
    monkeypatch.setenv("RC_CHECK_REPO", str(tmp_path / "khong-co"))
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    assert mk.thu_muc_khoa(tmp_path / "own") == tmp_path / "own"
