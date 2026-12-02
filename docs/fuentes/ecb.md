# Fuente: Banco Central Europeo (ECB Data Portal)

- **API**: `https://data-api.ecb.europa.eu/service/data/<flujo>/<clave>?format=csvdata&startPeriod=…`, sin clave.
- **Licencia**: reutilización gratuita citando la fuente (condiciones de uso del BCE).
- **Código**: `src/inversion/providers/ecb.py`; series en `config/series.yaml` (sección `ecb`).
- **Sin datos**: el BCE responde HTTP 200 con el cuerpo vacío; se interpreta como "nada nuevo".

## Series y reglas de `known_at`

| Dataset | Clave SDMX | Tabla | Desde | `known_at` |
|---|---|---|---|---|
| `fx_EURUSD`, `fx_EURGBP`, `fx_EURJPY`, `fx_EURCHF` | `EXR/D.<DIV>.EUR.SP00.A` | `fx_rate_daily` (unidades de divisa por 1 EUR) | 04-01-1999 | Día T a las 16:00 de Fráncfort + 1 h. La concertación es a las 14:15 CET y la publicación hacia las 16:00 CET |
| `rate_ESTR` | `EST/B.EU000A2X2A25.WT` | `risk_free_rate` (%) | 01-10-2019 | Siguiente día hábil TARGET a las 08:00 de Fráncfort + 1 h |
| `rate_EONIA` | `EON/D.EONIA_TO.RATE` | `risk_free_rate` (%) | 04-01-1999, **solo hasta el 30-09-2019** | Día T a las 19:00 de Fráncfort + 1 h. Desde octubre de 2019 era €STR + 8,5 pb y no se carga |
| `curve_EA_AAA`, `curve_EA_ALL` | `YC/B.U2.EUR.4F.G_N_{A,C}.SV_C_YM.SR_<plazo>` | `yield_curve` (%, cupón cero, Svensson) | 06-09-2004 | Siguiente día hábil TARGET a las 12:00 de Fráncfort + 1 h |

Plazos de las curvas: 3M, 6M, 1A, 2A, 3A, 5A, 7A, 10A, 20A y 30A.

**Calendario TARGET** (`src/inversion/calendar/target.py`): está implementado desde 2002. Las reglas de "día hábil
siguiente" rechazan fechas anteriores en vez de suponer un calendario. No afecta a los datos: €STR y curvas
empiezan después de 2002, y las reglas de tipos de cambio y EONIA son del mismo día.

**Naturaleza**: `hecho` si `OBS_STATUS = A` (valor normal). Cualquier otro estado (provisional, estimado…) se carga
como `estimacion`, con el estado en `quality_note`.

## Comprobación con datos reales (2026-12-02, 11:08 CET)

- La curva del 01-12-2026 todavía no estaba publicada (la regla dice 12:00 + 1 h), y el €STR del 01-12-2026 sí
  (publicado a las 08:00 del 02-12). Ningún `known_at` de las curvas es posterior a la descarga en la que llegó el dato.
- Carga completa: 4 × 7.148 tipos de cambio, 1.837 €STR, 5.311 EONIA y 2 × 56.850 puntos de curva. La segunda
  ejecución no añadió ninguna fila y no detectó correcciones.

## Supuestos y límites

- El `known_at` de un dato nuevo nunca es posterior a su descarga: `known_at = min(regla, descarga)`.
- Las horas de publicación vienen de la documentación pública del BCE. El margen de 1 h cubre retrasos normales.
  Una republicación posterior queda registrada como corrección, con su propio `known_at`.
- La ingesta incremental vuelve a pedir los últimos 15 días (`correction_window_days`) para detectar revisiones.

## Naturaleza (hito 0.9, 2026-12-02)

Las curvas `EA_ALL` y `EA_AAA` se cargan como `estimacion`, aunque `OBS_STATUS` sea "A". Son estadística oficial, pero cada rendimiento sale de un ajuste Svensson y no de un precio negociado. Los tipos (€STR, EONIA) y los cambios siguen como `hecho`. Lo cargado antes se reclasificó con versiones nuevas fechadas el 2026-12-02 (`inversion.ingest.reclassify`), sin UPDATE: una consulta con fecha anterior sigue viendo `hecho`.
