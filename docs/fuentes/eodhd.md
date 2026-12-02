# Fuente: EODHD (EOD Historical Data)

- **Plan**: EOD Historical All-World, mensual (19,99 €), contratado el 2026-12-02. Uso personal: se permite guardar
  los datos en local para uso privado; **prohibido redistribuirlos**. Nada de EODHD va a git (el raw y la base de
  datos están fuera del repositorio).
- **Clave**: `EODHD_API_KEY` en `.env`. Sin clave, la ingesta se abstiene y la programación `eodhd_diario` arranca en
  pausa. La clave (`api_token`) se elimina de URLs, manifiesto y logs, y no aparece en la representación de los
  adaptadores.
- **Límites**: 100.000 llamadas al día y 1.000 por minuto. Una llamada de precios, dividendos o splits cuesta 1. La
  ingesta usa 6 hilos con un intervalo mínimo global de 0,1 s (≤ 600 llamadas por minuto).
- **Código**: `src/inversion/providers/eodhd.py` (adaptadores), `src/inversion/ingest/listings.py` (maestro de
  instrumentos), `src/inversion/ingest/eodhd_job.py` (pasos). Configuración: `config/series.yaml`, sección `eodhd`.

```
uv run python -m inversion.ingest.cli eodhd                          # todos los pasos (incremental)
uv run python -m inversion.ingest.cli eodhd --stage listados         # solo listas de símbolos
uv run python -m inversion.ingest.cli eodhd --symbols SAN.MC --stage instrumentos
uv run python -m inversion.ingest.cli eodhd --replay --full          # reproceso desde raw
```

## Qué se descarga y por qué

- **Listas de símbolos**, activos y deslistados, de Xetra, Londres, Madrid, París, Ámsterdam, Bruselas, Lisboa y SIX.
  Tipos: ETFs y ETCs en todas; acciones y ETFs en Madrid.
- **Precios diarios, dividendos y splits de todos esos instrumentos**, también los deslistados. Descargar todo, y no
  una lista de candidatos elegida hoy, es lo que evita el sesgo de supervivencia: el universo se filtrará en cada
  fecha con criterios aplicados entonces (hito 0.8).
- **Niveles de índices**: IBEX 35, EURO STOXX 50, DAX (índice de rentabilidad bruta) y S&P 500; con dividendos
  (hito 0.4): S&P 500 TR, EURO STOXX 50 neto, STOXX 600 neto e IBEX TR; oro (`ORO_USD`), `BTC_USD` y `ETH_USD`
  (barra diaria UTC, bolsa `FX`). **EODHD no ofrece
  índices FTSE** en este plan (lista `INDX` comprobada).

## Lo comprobado con datos reales (2026-12-02)

| Pregunta | Respuesta |
|---|---|
| ¿El `close` viene ajustado por splits? | **No.** Apple: 499,23 el 28-08-2020 y 129,04 el 31-08-2020 (split 4:1). Test en vivo `test_close_is_unadjusted_across_apple_split` |
| ¿Cuadra con un cierre oficial? | IBEX 35 del 16-03-2020: 6.107,2 (cierre de BME), con tolerancia del 0,5 %. Test en vivo |
| ¿Hay deslistados? | Sí: acciones de Madrid (Popular, Abengoa, Bankia, Abertis…) y ETFs de todas las bolsas |
| ¿Precios de deslistados? | Sí, pero con **colas de relleno**: Popular sigue en 0,317 € con volumen 0 hasta el 13-06-2017 |
| Ampliaciones liberadas | Aparecen como splits pequeños (Santander 66/65 en 2011, 24/23 en 2020) |
| Composición histórica de índices | **No incluida**: la API devuelve 403 (requiere el plan de Fundamentales). Pospuesta a la Fase 6 |
| Plan gratuito | Recorta a un año y avisa en cada fila (`warning`): el adaptador rechaza esas respuestas |

## Cómo se guarda

- **Instrumento = cotización** (símbolo en una bolsa): `instrument`, su símbolo en `instrument_identifier_map` y sus
  atributos (ISIN, ticker, MIC, nombre, moneda, estado) en `instrument_attribute_history`. La clase de activo de
  ETFs y ETCs queda `sin_clasificar` hasta el hito 0.8.
- **Estado de cotización** (`listing_status`): un símbolo pasa a `deslistado` cuando **desaparece de la lista de
  activos**. Si a una lista de activos le falta más del 10 % (y más de 25 símbolos), se considera truncada y no se
  carga. Un símbolo que está en las dos listas sigue activo. Si la lista de deslistados trae un símbolo conocido con
  otro ISIN, EODHD lo ha reutilizado: `quality_event` `simbolo_reutilizado` y no se mezclan historias.
- **Historial de atributos** (`pit_aproximado`), deducido tras cargar precios:
  - versión histórica: los atributos de la primera lista vista, válidos desde la primera cotización y conocidos
    cuando se conoció ese primer precio. Sin ella, una consulta PIT de 2010 no vería el ISIN ni el nombre;
  - versión de cierre: `close_date` = última sesión **con negociación** (no la cola de relleno), conocida al final
    del siguiente día laborable. Las versiones observadas después se corrigen con una versión nueva que añade la
    fecha de cierre (sin UPDATE).
- **Precios** (`price_daily`): `close` sin ajustar, en la moneda de cotización tal como la da EODHD (**ojo: en
  Londres muchos cotizan en peniques, `GBX`**). `known_at` = cierre local de la bolsa + 3 h. El `adjusted_close` no se
  guarda: se recalcula con splits y dividendos.
- **Filas sin negociación** (volumen 0 y O = H = L = C): se guardan con `cuarentena` y la nota "sin negociación",
  para que nadie las use como precio negociable. (El plan decía `sospechoso`; se usa la marca `cuarentena`, que ya
  existe en el esquema.)
- **Dividendos** (`distribution`): importe sin ajustar (`unadjustedValue`). `known_at` = fin del día de anuncio si
  EODHD lo da y es anterior al ex; si no, el inicio del día ex (00:00 local). Dos pagos con el mismo día ex se suman.
- **Splits** (`corporate_action`): `ratio` = acciones nuevas por antigua. Ratio < 1 → `contrasplit`; entre 1 y 1,25 →
  `scrip` (ampliación liberada); mayor → `split`. `known_at` = inicio del día ex.
- **Índices** (`index_level_daily`): nivel de cierre, tipo de rentabilidad (`precio` o `bruto`) y moneda.
- **Sesión sin cerrar**: EODHD devuelve la sesión en curso con un "cierre" provisional. Si al descargar no había
  pasado el cierre + 3 h, la fila se descarta y llega en la descarga siguiente. (Error detectado en la carga
  inicial: 3 niveles de índices provisionales, retirados con evento `borrado_sesion_provisional`.)
- **Fecha cero de Unix**: una primera fila suelta fechada el 1969-12-31 (o 1970-01-01) y separada más de un año de
  la siguiente es un error del proveedor y se descarta. Se encontraron 77 (SIX), retiradas con evento
  `borrado_fecha_epoch`. No se filtran todas las fechas de esos años: el S&P 500 tiene historia real.

## Ingesta diaria

`eodhd_diario` en Dagster, a las 23:00 (hora de Madrid), de lunes a viernes: listas → precios, dividendos y splits
desde la última fecha menos 15 días (ventana de correcciones) → historial de atributos → índices. Los deslistados que
ya tienen precios no se vuelven a pedir. Si fallan más del 5 % de los datasets, el asset falla.

## Sesgos y límites conocidos

- **Rentabilidad de deslistado**: EODHD no da el valor final real (Popular: 0 €, no 0,317 €). El backtest tendrá que
  aplicar una regla de deslistado; aquí solo se marcan las colas de relleno y la fecha de última negociación.
- **Inicio del histórico**: depende del instrumento (Popular desde 2002, aunque cotizaba antes). El informe de
  cobertura muestra el primer precio por grupo.
- **Calendario por bolsa**: aún no hay calendarios de festivos de cada bolsa (hito 0.8): no se calculan huecos.
- **Atributos históricos**: el nombre o el ISIN de hoy se aplican desde la primera cotización (`pit_aproximado`).
- **Composición histórica de índices**: no disponible en este plan; sin ella, el universo de acciones fuera de
  Madrid no está libre de supervivencia (Fase 6).

## Estado

Carga inicial del 2026-12-02 (unas 40.000 llamadas, 6 hilos, ~70 min, 0 fallos):

| Tabla | Filas |
|---|---:|
| Instrumentos | 13.459 (9.666 activos y 3.793 deslistados) |
| `price_daily` | 22,2 millones |
| `distribution` | 80.666 |
| `corporate_action` | 755 |
| `index_level_daily` | 55.899 (4 índices) |

Segunda pasada: 0 filas nuevas. Raw verificado. Cobertura por bolsa, tipo y estado en
`docs/calidad/2026-12-02_cobertura.md`.
