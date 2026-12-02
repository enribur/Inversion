from __future__ import annotations

import stat
from datetime import UTC, datetime
from pathlib import Path

import pytest

from inversion.raw.store import RawIntegrityError, RawStore, sha256_hex

NOW = datetime(2026, 12, 2, 17, 30, tzinfo=UTC)


def _put(store: RawStore, content: bytes, dataset: str = "fx_EURUSD"):  # type: ignore[no-untyped-def]
    return store.put(
        content,
        provider="ecb",
        dataset=dataset,
        ext="csv",
        endpoint="https://x/y",
        params={"startPeriod": "2024-01-01"},
        downloaded_at=NOW,
        http_status=200,
    )


def test_roundtrip_and_content_addressed_path(tmp_path: Path) -> None:
    store = RawStore(tmp_path)
    ref = _put(store, b"KEY,TIME_PERIOD\n")
    sha = sha256_hex(b"KEY,TIME_PERIOD\n")
    assert ref.sha256 == sha
    assert ref.path == f"ecb/fx_EURUSD/{sha[:2]}/{sha}.csv.zst"
    assert ref.size_bytes == len(b"KEY,TIME_PERIOD\n")
    assert store.read(ref) == b"KEY,TIME_PERIOD\n"


def test_file_is_read_only_and_no_temp_left(tmp_path: Path) -> None:
    store = RawStore(tmp_path)
    ref = _put(store, b"abc")
    target = tmp_path / ref.path
    mode = stat.S_IMODE(target.stat().st_mode)
    assert mode & (stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH) == 0
    assert not [p for p in target.parent.iterdir() if p.name.startswith(".tmp-")]


def test_same_content_is_deduplicated(tmp_path: Path) -> None:
    store = RawStore(tmp_path)
    a, b = _put(store, b"abc"), _put(store, b"abc")
    assert a.path == b.path
    assert len(list(tmp_path.rglob("*.zst"))) == 1


def test_tampered_file_is_detected(tmp_path: Path) -> None:
    store = RawStore(tmp_path)
    ref = _put(store, b"original")
    target = tmp_path / ref.path
    target.chmod(0o644)
    target.write_bytes(b"no es zstd")
    with pytest.raises(RawIntegrityError):
        store.read(ref)
    with pytest.raises(RawIntegrityError):
        _put(store, b"original")  # al volver a guardar, se verifica en vez de sobrescribir


@pytest.mark.parametrize("bad", ["../etc", "a/b", "", ".oculto"])
def test_rejects_unsafe_path_components(tmp_path: Path, bad: str) -> None:
    with pytest.raises(ValueError):
        _put(RawStore(tmp_path), b"x", dataset=bad)


def test_rejects_naive_datetime(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        RawStore(tmp_path).put(
            b"x",
            provider="ecb",
            dataset="d",
            ext="csv",
            endpoint="e",
            params={},
            downloaded_at=datetime(2026, 1, 1),  # noqa: DTZ001
        )
