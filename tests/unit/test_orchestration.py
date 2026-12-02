from __future__ import annotations

import dagster as dg
import pytest

from inversion.ingest.load import LoadResult
from inversion.orchestration import definitions as d

DUMMY_ENV = "INVERSION_TEST_DAGSTER_DUMMY_URL"


@pytest.fixture
def resources(monkeypatch: pytest.MonkeyPatch) -> dict[str, d.IngestResources]:
    # create_engine no conecta: basta con una URL bien formada (ingest_dataset está simulado).
    monkeypatch.setenv(DUMMY_ENV, "postgresql+psycopg://u:p@localhost:1/nada")
    return {"ingest": d.IngestResources(database_url_env=DUMMY_ENV)}


def test_definitions_load_with_one_asset_per_ecb_dataset() -> None:
    repo = d.defs.get_repository_def()
    keys = {k.to_user_string() for k in repo.asset_graph.get_all_asset_keys()}
    assert {"ecb/fx_EURUSD", "ecb/rate_ESTR", "ecb/curve_EA_AAA"} <= keys
    assert {"eurostat/HICP_ES", "eurostat/GDP_QOQ_EA", "ine/CPI_ES"} <= keys
    assert "eodhd/diario" in keys


def test_schedules_after_publication_times() -> None:
    schedules = {s.name: s for s in d.defs.schedules or []}  # type: ignore[union-attr]
    assert schedules["ecb_fx_diario"].cron_schedule == "30 17 * * 1-5"
    assert schedules["ecb_tipos_y_curvas_diario"].cron_schedule == "30 13 * * 1-5"
    assert schedules["macro_diario"].cron_schedule == "30 12 * * 1-5"
    assert schedules["eodhd_diario"].cron_schedule == "0 23 * * 1-5"
    assert all(s.execution_timezone == "Europe/Madrid" for s in schedules.values())


def test_asset_materialization_reports_counts(
    monkeypatch: pytest.MonkeyPatch, resources: dict[str, d.IngestResources]
) -> None:
    calls: list[str] = []

    def fake_ingest(adapter, **kwargs):  # type: ignore[no-untyped-def]
        calls.append(adapter.dataset)
        return LoadResult(adapter.table, 5, 2, 3, 0)

    monkeypatch.setattr(d, "ingest_dataset", fake_ingest)
    asset = next(a for a in d.build_assets() if a.key.to_user_string() == "ecb/fx_EURUSD")
    result = dg.materialize([asset], resources=resources)
    assert result.success
    assert calls == ["fx_EURUSD"]
    mat = result.asset_materializations_for_node(asset.op.name)[0]
    assert mat.metadata["nuevas"].value == 2


def test_failing_asset_does_not_block_others(
    monkeypatch: pytest.MonkeyPatch, resources: dict[str, d.IngestResources]
) -> None:
    def fake_ingest(adapter, **kwargs):  # type: ignore[no-untyped-def]
        if adapter.dataset == "fx_EURGBP":
            raise RuntimeError("fuente caída")
        return LoadResult(adapter.table, 1, 1, 0, 0)

    monkeypatch.setattr(d, "ingest_dataset", fake_ingest)
    assets = [a for a in d.build_assets() if a.group_names_by_key.get(a.key) == "ecb_fx"]
    result = dg.materialize(assets, resources=resources, raise_on_error=False)
    ok = {e.asset_key.to_user_string() for e in result.get_asset_materialization_events()}
    assert "ecb/fx_EURGBP" not in ok
    assert {"ecb/fx_EURUSD", "ecb/fx_EURJPY", "ecb/fx_EURCHF"} <= ok
