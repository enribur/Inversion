"""Almacén raw inmutable (docs/plan_hito_0_3.md §1).

Cada respuesta descargada se guarda tal cual (bytes originales), comprimida con zstd, en una ruta
direccionada por su contenido:

    <raíz>/<proveedor>/<dataset>/<sha[:2]>/<sha256>.<ext>.zst

El SHA-256 se calcula sobre los bytes **sin comprimir**. Un fichero se escribe una sola vez
(temporal + renombrado atómico) y queda en solo lectura. Si ya existe, se verifica su contenido
en lugar de reescribirlo.
"""

from __future__ import annotations

import hashlib
import os
import re
import stat
import tempfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import zstandard

from inversion.core.timeutil import ensure_utc

COMPRESSION = "zstd"
_SAFE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


class RawIntegrityError(RuntimeError):
    """El contenido de un fichero raw no coincide con su hash: alterado o corrupto."""


@dataclass(frozen=True)
class RawRef:
    """Descripción de una descarga guardada en raw (lo que se registra en el manifiesto)."""

    provider: str
    dataset: str
    endpoint: str
    params: dict[str, str]
    downloaded_at: datetime
    sha256: str
    path: str  # relativa a la raíz del almacén
    size_bytes: int
    content_type: str | None
    http_status: int | None
    license: str | None
    compression: str = COMPRESSION
    raw_file_id: int | None = None


def _check_component(name: str, value: str) -> None:
    if not _SAFE.match(value) or ".." in value:
        raise ValueError(f"{name} no válido para una ruta raw: {value!r}")


def sha256_hex(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


class RawStore:
    def __init__(self, root: Path) -> None:
        self.root = root

    def relative_path(self, provider: str, dataset: str, sha: str, ext: str) -> str:
        for name, value in (("provider", provider), ("dataset", dataset), ("ext", ext)):
            _check_component(name, value)
        return f"{provider}/{dataset}/{sha[:2]}/{sha}.{ext}.zst"

    def put(
        self,
        content: bytes,
        *,
        provider: str,
        dataset: str,
        ext: str,
        endpoint: str,
        params: dict[str, str],
        downloaded_at: datetime,
        content_type: str | None = None,
        http_status: int | None = None,
        license: str | None = None,
    ) -> RawRef:
        sha = sha256_hex(content)
        rel = self.relative_path(provider, dataset, sha, ext)
        target = self.root / rel
        if target.exists():
            self._verify_file(target, sha)
        else:
            self._write_atomic(target, zstandard.ZstdCompressor(level=10).compress(content))
        return RawRef(
            provider=provider,
            dataset=dataset,
            endpoint=endpoint,
            params=dict(params),
            downloaded_at=ensure_utc(downloaded_at),
            sha256=sha,
            path=rel,
            size_bytes=len(content),
            content_type=content_type,
            http_status=http_status,
            license=license,
        )

    def read(self, ref: RawRef) -> bytes:
        return self.read_path(ref.path, ref.sha256)

    def read_path(self, rel: str, sha: str) -> bytes:
        return self._verify_file(self.root / rel, sha)

    @staticmethod
    def _verify_file(path: Path, sha: str) -> bytes:
        try:
            content = zstandard.ZstdDecompressor().decompress(path.read_bytes())
        except zstandard.ZstdError as exc:
            raise RawIntegrityError(f"fichero raw ilegible: {path}") from exc
        if sha256_hex(content) != sha:
            raise RawIntegrityError(f"hash no coincide: {path}")
        return content

    @staticmethod
    def _write_atomic(target: Path, data: bytes) -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=target.parent, prefix=".tmp-")
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(data)
                fh.flush()
                os.fsync(fh.fileno())
            os.chmod(tmp, stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)
            os.replace(tmp, target)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise
