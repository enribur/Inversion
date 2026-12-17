"""Operación diaria del 2.6: avisos por email, señal de vida y copias de seguridad (sin red, sin
servidor de correo y sin pg_dump: dobles de prueba)."""

from __future__ import annotations

import json
import os
import subprocess
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
import sqlalchemy as sa

from inversion.db.schema import alert, notification, order_plan, order_submission, portfolio_event
from inversion.ops import backup as B
from inversion.ops import heartbeat as H
from inversion.ops import mail_html as MH
from inversion.ops import notify as N

NOW = datetime(2027, 3, 2, 9, 0, tzinfo=UTC)


class FakeMailer:
    def __init__(self, fail: bool = False) -> None:
        self.sent: list[tuple[str, str]] = []
        self.html: list[str | None] = []
        self.fail = fail

    def send(self, subject: str, body: str, html: str | None = None) -> None:
        if self.fail:
            raise OSError("SMTP caído")
        self.sent.append((subject, body))
        self.html.append(html)


def _db() -> sa.Engine:
    eng = sa.create_engine("sqlite://")
    for t in (alert, notification, order_plan, order_submission, portfolio_event):
        t.create(eng)
    return eng


def _alert(db: sa.Engine, level: str, msg: str, at: datetime = NOW) -> None:
    with db.begin() as conn:
        conn.execute(alert.insert().values(account="sombra", level=level, kind="prueba",
                                           message=msg, at=at))  # fmt: skip


def test_urgent_alerts_go_out_once_and_a_failed_send_is_retried() -> None:
    db = _db()
    _alert(db, "urgente", "reconciliación fallida")
    _alert(db, "aviso", "solo en el resumen")
    down = FakeMailer(fail=True)
    with pytest.raises(OSError):
        N.dispatch_urgent(db, down, NOW)
    m = FakeMailer()
    assert N.dispatch_urgent(db, m, NOW) == 1  # no se perdió al fallar el correo
    assert "URGENTE" in m.sent[0][0] and "reconciliación fallida" in m.sent[0][1]
    assert "solo en el resumen" not in m.sent[0][1]
    assert N.dispatch_urgent(db, m, NOW) == 0 and len(m.sent) == 1  # no se repite
    _alert(db, "urgente", "otra")
    assert N.dispatch_urgent(db, m, NOW) == 1 and "otra" in m.sent[1][1]


def test_daily_and_monthly_digests_once_each_with_the_day_alerts() -> None:
    db = _db()
    _alert(db, "aviso", "dato atrasado", NOW)
    _alert(db, "aviso", "de ayer", NOW - timedelta(days=1))
    m = FakeMailer()
    assert N.daily_digest(db, m, date(2027, 3, 2), NOW)
    assert not N.daily_digest(db, m, date(2027, 3, 2), NOW)
    body = m.sent[0][1]
    assert "dato atrasado" in body and "de ayer" not in body and "Alertas (1)" in body
    assert N.monthly_digest(db, m, date(2027, 3, 31), NOW)
    assert "Alertas (2)" in m.sent[1][1] and not N.monthly_digest(db, m, date(2027, 3, 1), NOW)


def test_the_digest_counts_orders_by_their_last_status_not_every_note() -> None:
    """Caso del 2026-12-09: 5 órdenes, rechazadas dos veces y enviadas al tercer intento; cada
    intento apunta «enviando» y luego el estado. El resumen decía «enviando 15», como si hubiera
    15 órdenes en el aire, y cambiaba las comas entre elementos por puntos."""
    db = _db()
    rows = []
    for attempt, final in enumerate(("rechazada", "rechazada", "enviada")):
        for k in range(5):
            for st in ("enviando", final):
                rows.append({"account": "ibkr_prueba", "order_ref": f"sim-1-{k}",
                             "day": date(2027, 3, 2), "status": st, "detail": "", "order": {},
                             "recorded_at": NOW + timedelta(minutes=attempt)})  # fmt: skip
    with db.begin() as conn:
        conn.execute(order_submission.insert(), rows)
        conn.execute(portfolio_event.insert().values(
            account="ibkr_prueba", ref="ap", kind="aportacion", valid_from=date(2027, 3, 1),
            known_at=NOW, cash_eur=2000.0, instrument_id=None, qty=0.0, fee_eur=0.0,
            withheld_eur=0.0))  # fmt: skip
    m = FakeMailer()
    assert N.daily_digest(db, m, date(2027, 3, 2), NOW)
    body = m.sent[0][1]
    assert "órdenes: enviada 5 (antes, 10 intentos rechazados)" in body, body
    assert "enviando" not in body
    assert "caja 2.000,00 € · aportado en el periodo 2.000,00 €" in body
    # Enviadas y sin ejecuciones todavía: llegan con el extracto Flex de mañana.
    assert "operaciones 0 (las ejecuciones llegan con el extracto de IBKR)" in body
    html = m.html[0] or ""
    assert "Simulacro IBKR" in html and "2.000 €" in html and "10 reintentos" in html
    assert "pendientes del extracto" in html and "Martes 2 de marzo" in html


def _event(db: sa.Engine, ref: str, kind: str, cash: float, qty: float = 0.0,
           iid: int | None = None, reverses: str | None = None) -> None:  # fmt: skip
    with db.begin() as conn:
        conn.execute(portfolio_event.insert().values(
            account="sombra", ref=ref, kind=kind, valid_from=date(2027, 3, 1), known_at=NOW,
            cash_eur=cash, instrument_id=iid, qty=qty, fee_eur=0.0, withheld_eur=0.0,
            reverses=reverses))  # fmt: skip


def test_the_digest_reads_the_book_without_voided_moves_and_counts_positions() -> None:
    """La caja sumaba todas las filas, también las anuladas; y la caja sola, en grande, parecía
    el patrimonio: ahora se dicen las posiciones."""
    db = _db()
    _event(db, "ap", "aportacion", 1000.0)
    _event(db, "c1", "compra", -300.0, 3.0, 7)
    _event(db, "c2", "compra", -200.0, 2.0, 8)
    _event(db, "c2-x", "anulacion", 0.0, reverses="c2")  # la compra c2 no ocurrió
    m = FakeMailer()
    assert N.daily_digest(db, m, date(2027, 3, 2), NOW)
    body, html = m.sent[0][1], m.html[0] or ""
    assert "caja 700,00 €" in body and "posiciones: 1" in body and "operaciones 1" in body
    assert "en caja" in html and "y 1 posición<" in html
    v = MH.AccountView("a", 0.0, 0.0, 0, {}, 0, "", "")
    assert MH.holdings(replace(v, positions=5)) == "y 5 posiciones"  # sin tilde en plural
    assert MH.holdings(v) == ""


def test_the_html_puts_urgent_alerts_first_and_caps_the_list() -> None:
    from inversion.ops import mail_html as MH

    db = _db()
    _event(db, "ap", "aportacion", 250.0)
    for k in range(MH.MAX_ALERTS + 3):
        _alert(db, "aviso", f"aviso {k}", NOW + timedelta(minutes=k))
    _alert(db, "urgente", "la importante", NOW + timedelta(hours=1))
    m = FakeMailer()
    assert N.monthly_digest(db, m, date(2027, 3, 31), NOW + timedelta(days=1))
    html, body = m.html[0] or "", m.sent[0][1]
    assert html.index("la importante") < html.index("aviso 0")
    assert f"y {MH.MAX_ALERTS + 4 - MH.MAX_ALERTS} más" in html and "aviso 10" not in html
    assert "aviso 10" in body  # el texto las lleva todas
    assert "órdenes este mes" in html and "órdenes hoy" not in html


def test_mail_config_comes_only_from_the_environment_and_never_shows_the_password(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for k in ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD", "ALERT_TO"):
        monkeypatch.delenv(k, raising=False)
    with pytest.raises(N.NotConfigured, match="SMTP_HOST"):
        N.SmtpMailer.from_env()
    monkeypatch.setenv("SMTP_HOST", "smtp.example.org")
    monkeypatch.setenv("SMTP_USER", "u@example.org")
    monkeypatch.setenv("SMTP_PASSWORD", "secreto-de-prueba")
    monkeypatch.setenv("ALERT_TO", "t@example.org")
    m = N.SmtpMailer.from_env()
    assert m.port == 587 and "secreto" not in repr(m) and "secreto" not in str(m)


def test_the_mail_is_multipart_from_inversion_and_never_carries_the_password(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    got: list[Any] = []

    class FakeSMTP:
        def __init__(self, *a: Any, **k: Any) -> None: ...
        def __enter__(self) -> FakeSMTP:
            return self

        def __exit__(self, *a: Any) -> None: ...
        def starttls(self, **k: Any) -> None: ...
        def login(self, user: str, password: str) -> None: ...
        def send_message(self, msg: Any) -> None:
            got.append(msg)

    monkeypatch.setattr(N.smtplib, "SMTP", FakeSMTP)
    N.SmtpMailer("h", 587, "u@example.org", "secreto-de-prueba", "t@example.org").send(
        "asunto", "texto", "<p>html</p>"
    )
    msg = got[0]
    assert str(msg["From"]) == "Inversión <u@example.org>"
    assert [p.get_content_type() for p in msg.iter_parts()] == ["text/plain", "text/html"]
    assert "secreto" not in msg.as_string()


def test_the_status_band_follows_the_worst_alert_and_texts_are_readable() -> None:
    from inversion.ops import mail_html as MH

    db = _db()
    m = FakeMailer()
    assert N.daily_digest(db, m, date(2027, 3, 2), NOW)
    assert "Todo en orden" in (m.html[0] or "") and "Todo en orden" in m.sent[0][0]
    db2 = _db()
    _alert(db2, "aviso", "dato atrasado")
    _alert(db2, "urgente", "IBKR (Cancelled): 10311 Esta orden se enrutar\\u00e1 a IBIS2 <b>")
    _alert(db2, "urgente", "sim-1-EUNL.XETRA: IBKR: ; sim-1-XEON.XETRA: IBKR:  (¿API?)")
    m2 = FakeMailer()
    assert N.daily_digest(db2, m2, date(2027, 3, 2), NOW)
    html, body = m2.html[0] or "", m2.sent[0][1]
    assert "2 alertas urgentes" in html and MH.RED in html and "URGENTE" in html
    assert "enrutará" in html and "enrutará" in body and "\\u00e1" not in body
    assert "&lt;b&gt;" in html and "<b>" not in html  # el texto de IBKR no se interpreta
    assert "IBKR: sin detalle; sim-1-XEON.XETRA: IBKR: sin detalle (¿API?)" in body
    db3 = _db()
    _alert(db3, "aviso", "dato atrasado")
    m3 = FakeMailer()
    assert N.daily_digest(db3, m3, date(2027, 3, 2), NOW)
    assert "1 aviso" in (m3.html[0] or "") and MH.AMBER in (m3.html[0] or "")
    assert MH.brief("x" * 300).endswith("…") and len(MH.brief("x" * 300)) == MH.BRIEF
    assert N.dispatch_urgent(db2, m2, NOW) == 2 and "Qué hacer" in (m2.html[-1] or "")


def test_heartbeat_sends_nothing_without_https_config_and_never_raises(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("HEALTHCHECK_URL", raising=False)
    assert H.ping() == "sin configurar"
    assert H.ping(url="http://hc-ping.example/x") == "URL no https: no se envía"
    seen: list[Any] = []

    class Resp:
        status = 200

        def __enter__(self) -> Resp:
            return self

        def __exit__(self, *a: object) -> None:
            pass

    def fake(req: Any, timeout: float) -> Resp:
        seen.append(req)
        return Resp()

    monkeypatch.setattr(H.urllib.request, "urlopen", fake)
    assert H.ping("fail", url="https://hc-ping.example/abc") == "enviado"
    assert seen[0].full_url == "https://hc-ping.example/abc/fail" and seen[0].data == b""
    assert seen[0].get_header("User-agent") == H.USER_AGENT

    def down(req: Any, timeout: float) -> Resp:
        raise OSError("sin red")

    monkeypatch.setattr(H.urllib.request, "urlopen", down)
    res = H.ping(url="https://hc-ping.example/abc")
    assert res == "fallo: OSError" and "abc" not in res


# --- copias -----------------------------------------------------------------------------------


def _fake_pg(calls: list[list[str]], data: bool = True) -> Any:
    def run(cmd: list[str], **kw: Any) -> subprocess.CompletedProcess[str]:
        calls.append(cmd)
        assert "PGPASSWORD" in kw["env"] and not any("secreto" in c for c in cmd)
        if cmd[0] == "pg_dump":
            Path(cmd[cmd.index("--file") + 1]).write_bytes(b"PGDMP copia")
            return subprocess.CompletedProcess(cmd, 0, "", "")
        return subprocess.CompletedProcess(cmd, 0, "; TABLE DATA public x\n" if data else "", "")

    return run


def _ledger_db() -> sa.Engine:
    eng = sa.create_engine("sqlite://")
    with eng.begin() as conn:
        for t in B.COUNTED:
            conn.execute(sa.text(f'CREATE TABLE "{t}" (id INTEGER)'))
        conn.execute(sa.text('INSERT INTO "portfolio_event" VALUES (1), (2)'))
    return eng


URL = "postgresql+psycopg://inversion:secreto@localhost:5432/inversion"


def test_an_empty_or_relative_backup_dir_is_no_disk(monkeypatch: pytest.MonkeyPatch,
                                                    tmp_path: Path) -> None:  # fmt: skip
    monkeypatch.chdir(tmp_path)
    (tmp_path / B.MARKER).write_text("")  # una marca en la carpeta actual no vale
    monkeypatch.setenv("INVERSION_BACKUP_DIR", "")
    with pytest.raises(B.TargetMissing, match="sin definir"):
        B.target()
    with pytest.raises(B.TargetMissing):
        B.target(".")


def test_no_marker_no_backup(tmp_path: Path) -> None:
    with pytest.raises(B.TargetMissing):
        B.backup(_ledger_db(), URL, date(2027, 3, 2), [], root=tmp_path, run=_fake_pg([]))
    assert not any(tmp_path.iterdir())  # nada escrito: nunca al disco equivocado


def test_backup_dumps_verifies_snapshots_and_records_a_manifest(tmp_path: Path) -> None:
    (tmp_path / B.MARKER).write_text("")
    raw = tmp_path.parent / f"{tmp_path.name}_raw"
    (raw / "eodhd").mkdir(parents=True)
    (raw / "eodhd" / "a.json").write_text("1")
    (raw / "eodhd" / "b.json").write_text("2")
    calls: list[list[str]] = []
    r1 = B.backup(_ledger_db(), URL, date(2027, 3, 1), [("raw", raw)], tmp_path, _fake_pg(calls))
    assert r1.dump.name == "inversion-2027-03-01.dump" and r1.counts["portfolio_event"] == 2
    assert [c[0] for c in calls] == ["pg_dump", "pg_restore"]
    man = json.loads((tmp_path / "db" / "inversion-2027-03-01.json").read_text())
    assert man["sha256"] == r1.sha256 and man["counts"]["portfolio_event"] == 2
    (raw / "eodhd" / "b.json").write_text("cambia")
    os.utime(raw / "eodhd" / "b.json", (1, 1))
    r2 = B.backup(_ledger_db(), URL, date(2027, 3, 2), [("raw", raw)], tmp_path, _fake_pg([]))
    assert (r2.raw_files, r2.linked) == (2, 1)  # a.json, enlazado; b.json, copiado
    a1, a2 = (tmp_path / "raw" / d / "eodhd" / "a.json" for d in ("2027-03-01", "2027-03-02"))
    assert a1.stat().st_ino == a2.stat().st_ino
    assert (tmp_path / "raw" / "2027-03-02" / "eodhd" / "b.json").read_text() == "cambia"


def test_a_dump_without_table_data_is_discarded(tmp_path: Path) -> None:
    (tmp_path / B.MARKER).write_text("")
    with pytest.raises(RuntimeError, match="no contiene datos"):
        B.backup(_ledger_db(), URL, date(2027, 3, 2), [], tmp_path, _fake_pg([], data=False))
    assert not list((tmp_path / "db").glob("*.dump"))


def test_retention_keeps_14_daily_and_the_first_of_each_month_for_a_year(tmp_path: Path) -> None:
    (tmp_path / "db").mkdir()
    days = [date(2026, 1, 1) + timedelta(days=i) for i in range(500)]
    for d in days:
        (tmp_path / "db" / f"inversion-{d}.dump").write_text("x")
        (tmp_path / "db" / f"inversion-{d}.json").write_text("{}")
    B.prune(tmp_path, days[-1])
    left = sorted(date.fromisoformat(p.stem[-10:]) for p in (tmp_path / "db").glob("*.dump"))
    assert left[-14:] == days[-14:]
    firsts = [d for d in left if d.day == 1]
    assert len(firsts) in (12, 13) and min(firsts) >= days[-1] - timedelta(days=31 * 12)
    assert len(left) <= 14 + 13


def test_a_missing_data_directory_fails_the_backup_instead_of_an_empty_ok(tmp_path: Path) -> None:
    """Sin el directorio de datos brutos (volumen no montado en el contenedor), la copia falla:
    antes salía «OK» con 0 ficheros (segunda revisión independiente 2026-12-16, 7)."""
    (tmp_path / B.MARKER).write_text("")
    with pytest.raises(RuntimeError, match="falta el directorio raw"):
        B.backup(_ledger_db(), URL, date(2027, 3, 2), [("raw", tmp_path / "no_existe")],
                 tmp_path, _fake_pg([]))  # fmt: skip


def test_leftovers_of_failed_dumps_are_pruned(tmp_path: Path) -> None:
    (tmp_path / "db").mkdir()
    old = tmp_path / "db" / "inversion-2027-03-01.dump.part"
    today = tmp_path / "db" / "inversion-2027-03-05.dump.part"  # la de hoy puede estar en curso
    old.write_text("x")
    today.write_text("x")
    B.prune(tmp_path, date(2027, 3, 5))
    assert not old.exists() and today.exists()


def test_the_daily_digest_picks_up_alerts_after_the_previous_one() -> None:
    """Las alertas de después del resumen de las 21:00, las del fin de semana o las de un día en
    que el correo falló salen en el siguiente resumen (antes no salían en ninguno)."""
    db = _db()
    m = FakeMailer()
    fri = datetime(2027, 3, 5, 20, 0, tzinfo=UTC)  # viernes, 21:00 en Madrid
    assert N.daily_digest(db, m, date(2027, 3, 5), fri)
    _alert(db, "aviso", "tarde del viernes", fri + timedelta(hours=2))
    _alert(db, "aviso", "domingo", fri + timedelta(days=2))
    mon = fri + timedelta(days=3)
    assert N.daily_digest(db, m, date(2027, 3, 8), mon)
    body = m.sent[-1][1]
    assert "tarde del viernes" in body and "domingo" in body and "Alertas (2)" in body
    _alert(db, "aviso", "martes", mon + timedelta(hours=1))
    assert N.daily_digest(db, m, date(2027, 3, 9), mon + timedelta(days=1))
    assert "domingo" not in m.sent[-1][1] and "martes" in m.sent[-1][1]  # sin repetir


def test_a_phase_transition_copy_goes_apart_is_restored_and_never_overwritten(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import inversion.ops.transition as T

    restored: list[Path] = []

    def fake_restore(engine: Any, url: str, root: Path, run: Any, scratch: str) -> dict[str, Any]:
        restored.append(Path(root))
        return {"copia": "x", "recuentos": {"portfolio_event": 2}}

    monkeypatch.setattr(T, "restore_test", fake_restore)
    raw = tmp_path / "datos" / "raw"
    raw.mkdir(parents=True)
    (raw / "a.parquet").write_bytes(b"x")
    disk = tmp_path / "copias"
    disk.mkdir()
    with pytest.raises(B.TargetMissing):  # sin el disco conectado no se copia nada
        T.transition_copy(_ledger_db(), URL, "fase4-a-fase5", [("raw", raw)], disk, _fake_pg([]))
    (disk / B.MARKER).write_text("")
    with pytest.raises(ValueError, match="no válido"):
        T.transition_copy(_ledger_db(), URL, "../x", [("raw", raw)], disk, _fake_pg([]))
    out = T.transition_copy(_ledger_db(), URL, "fase4-a-fase5", [("raw", raw)], disk, _fake_pg([]))
    dest = disk / "transiciones" / "fase4-a-fase5"
    assert out["recuentos"]["portfolio_event"] == 2 and restored == [dest]
    assert (dest / "transicion.json").exists() and list((dest / "db").glob("*.dump"))
    assert not (disk / "db").exists()  # nada en la carpeta de las diarias (fuera de la poda)
    with pytest.raises(FileExistsError):
        T.transition_copy(_ledger_db(), URL, "fase4-a-fase5", [("raw", raw)], disk, _fake_pg([]))
