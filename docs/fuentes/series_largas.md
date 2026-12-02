# Fuentes: series largas (hito 0.4)

Código: `src/inversion/providers/longhist.py`. Tabla: `long_history_series` (`unit`, `currency`, `frequency`).
Dagster: grupo `series_largas`, sábados a las 09:00. Ficheros completos en cada descarga (la historia se revisa).
Nada de estos datos va a git: los tests usan ficheros sintéticos generados en el propio test.

```
uv run python -m inversion.ingest.cli french     # también aqr, shiller, jst
```

| Fuente | Series (`series_code`) | Frecuencia e inicio | Unidad | Licencia |
|---|---|---|---|---|
| Kenneth French | `FF_US_*` (1926-07), `FF_DEV_*` (1990-07), `FF_EUR_*` (1990-07), `FF_EM_*` (1989-07); `MKTRF`, `RF`, `SMB`, `HML` | Mensual | % mensual, USD | Uso libre citando la fuente |
| AQR | `AQR_TSMOM`, `_CM`, `_EQ`, `_FI`, `_FX` | Mensual desde 1985-01 | Rentabilidad en exceso (decimal), USD | Uso de investigación; no redistribuir |
| Shiller | `SHILLER_P`, `_D`, `_E`, `_CPI`, `_GS10` | Mensual desde 1871-01 | Ver abajo | Uso libre citando la fuente |
| Macrohistory JST R6 | `JST_<ISO>_<var>`: `eq_tr`, `bond_tr`, `bill_rate`, `cpi`, `ltrate`, `stir`; 18 países | Anual, 1870-2020 | Moneda local | No comercial, citando la fuente |

## Regla de `known_at`

Ninguna fuente publica vintages. Carga histórica: fin del periodo + retraso conservador (`pit_aproximado`); después,
lo nuevo o corregido se conoce cuando se descarga (`ingest.runner`).

| Fuente | Retraso histórico | Por qué |
|---|---|---|
| French | fin de mes + 60 días | El CSV de EE. UU. con datos hasta 09-2026 es del 26-10-2026 (26 días); el internacional, 19 días |
| AQR | fin de mes + 270 días | El 02-12-2026 el último mes publicado es 05-2026 (≈ 185 días) |
| Shiller | precio y bono: + 7 días; IPC: + 30; dividendos y beneficios: + 180 | D y E son interpolaciones de datos trimestrales publicados con retraso |
| JST | fecha del fichero publicado (10-07-2024) o fin del año, la posterior | La base entera es una reconstrucción posterior |

Tests: `tests/lookahead/test_known_at_rules.py` (retrasos observados) y `tests/integration/test_ingest_longhist.py`
(revisión de la historia: el valor antiguo se ve hasta la descarga de la revisión).

## Advertencias

- **French y AQR rehacen toda la historia** en cada actualización. Cada revisión queda como versión nueva con
  `quality_event`, pero la historia anterior a la primera descarga es la versión de hoy (`pit_aproximado`).
- **AQR TSMOM** es una cartera de investigación, bruta de costes y comisiones (nota en cada fila).
- **Shiller**: `SHILLER_P` es la **media mensual** de cierres, no el cierre de fin de mes (suaviza la volatilidad).
  `SHILLER_D` y `SHILLER_E` son `estimacion` (interpolados). Las notas al pie del fichero ("Nov price is Nov 12th
  close", "Oct/Nov CPI estimated") marcan como `estimacion` los meses provisionales. El enlace de descarga cambia
  con cada actualización: si da 404, buscar el nuevo en https://shillerdata.com/ (`config/providers.yaml`).
- **JST**: solo para escenarios y asignación estratégica, nunca para validar señales. Los valores traen ruido de
  precisión simple (~1e-9) del propio fichero.
- **Oro** (`ORO_USD`, EODHD `XAUUSD.FOREX`, desde 1979-12) en `index_level_daily`: la barra diaria cierra a las
  00:00 UTC; `known_at` = 23:59 UTC + 3 h (bolsa `FX`).
- **Marco alemán** (`DEMUSD`, FRED `EXGEUS`): media mensual 1971-2001, usada para pasar a EUR antes de 1999. La
  serie diaria `DEXGEUS` ya no existe en FRED.

## Empalmes

`src/inversion/splice/` y `config/empalmes.yaml`. Informe: `uv run python -m inversion.splice.report` →
`docs/calidad/<fecha>_empalmes.md`.

## Naturaleza (hito 0.9, 2026-12-02)

Las series `AQR_TSMOM*` se cargan como `estimacion`: son el resultado de un backtest de investigación (bruto de costes), no rentabilidades de una cartera real. Lo cargado antes se reclasificó con versiones nuevas fechadas el 2026-12-02, sin UPDATE.
