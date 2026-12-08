# Auditoría de las Fases 0, 1 y 2 (2026-12-08)

Cuatro revisiones independientes en solo lectura (datos point-in-time, validez del backtest, seguridad
operativa, documentos y puertas), con los hallazgos importantes comprobados después en el código.
Sigue a la auditoría del 2026-12-04. Sin hallazgos críticos mientras no haya dinero real; varios
pasan a críticos antes de la Fase 5. Ningún arreglo aplicado: este documento los propone.

## Estado real de las puertas

| Puerta | Estado |
|---|---|
| Fase 0 (calidad, reconciliación, referencias, MLflow) | Cumplida; el no-lookahead por variable, débil (D3) |
| Fase 1 · asignación frente a alternativas | No cumplida; aceptada por el titular («gana por eliminación») |
| Fase 1 · DSR y PBO | DSR 0,949 con el N bruto 295 (umbral 0,95); pasa con el N efectivo 11, fijado tras ver la cifra; PBO 0,28 sustituida por un proxy → aceptada por el titular, no superada |
| Fase 2 · 2.0-2.4 (libro, Risk Engine, órdenes, simulacros) | Cumplida en tests; falta la vigilancia (G2) y los límites en el bróker (G3) |
| Fase 2 · 2.7 backtest | Límites ✘ (2 violaciones), aceptada por el titular tras ver el resultado; medida con ejecución al cierre, que ya no rige (B1) |
| Fase 2 · 2.7 auditoría de registro y preregistros | No hecha |
| Fase 2 · 2.5 semana de órdenes en paper | En curso (simulacro desde el 2026-12-09) |
| Fase 2 · 2.6 dos semanas sin intervención | No empezada; correo, señal de vida y copias sin configurar |

## Seguridad operativa (circuito de órdenes)

- **O1 · Hombre muerto una sesión por detrás** (`guard/killswitch.py:129-149`). En producción la señal
  de vida la escribe la mañana siguiente; si falla la importación de hoy, la de ayer (27,5 h, plazo
  36 h) deja pasar el envío de las 11:00 con el plan anterior. Arreglo: exigir la decisión de
  `prev_session` o una señal de hoy.
- **O2 · Sin exclusión entre envíos** (`docker/dagster/dagster.yaml`: 2 ejecuciones simultáneas;
  `submit_plan` sin bloqueo). Un relanzamiento manual a la vez que el programado envía dos veces;
  una mañana lenta solapada con las 11:00 congela en falso. Arreglo: `pg_advisory_xact_lock` por
  cuenta y límite de concurrencia por etiqueta en Dagster.
- **O3 · La prohibición de operar en real depende de un YAML** (`cuentas_permitidas`, redirigible con
  `INVERSION_CONFIG_DIR`; el puerto no se comprueba). Arreglo: prefijo `DU` fijo en el código con
  test, rechazo de los puertos de la cuenta real (4001/7496).
- **O4 · Liquidez mínima no vigilada por debajo de 6.667 €** (`guard/verifier.py:264-267`): con 100 € +
  250 €/mes, unos dos años sin la segunda llave en liquidez. Arreglo: comprobarla siempre, o que el
  titular acepte la desviación por escrito.
- **O5 · El token Flex se envía a la URL que devuelve la respuesta** (`broker/flex.py:103-106`; solo se
  exige https). Arreglo: exigir el dominio de IBKR.
- Menores: el simulacro deja en «enviando» una orden con un error que no sea `BrokerDown` y la
  reenviaría sin consultar; rechazos asíncronos de IBKR tras 2 s quedan como «enviada»; una
  ejecución parcial no reenvía el resto (conservador); el verificador recibe cierres y la bandera
  de emergencia del proceso principal.

## Datos point-in-time

- **D1 · El Risk Engine decide con el `Market` en su última versión** (`backtest/data.py:18-22`, usado
  en `runtime/daily.py:211-236`), aunque el docstring dice que las decisiones no lo usan. En
  producción coincide con lo conocido; en la puerta y el gemelo, no. Arreglo: `Market` de decisión
  con `known_at ≤ decision_as_of(day)`.
- **D2 · Calendario de frescura con barras futuras** (`runtime/daily.py:235`). En el backtest, un
  precio sin barra del día pasa por fresco; en producción se abstendría: la puerta fue menos
  prudente que el sistema. Arreglo: recortar a `≤ day` o usar el calendario de bolsa, con test.
- **D3 · Funciones de decisión sin test de no-lookahead**: `load_history`, `daily_sources`, `_etf`,
  `build_shapes`, `index_returns`, `usd_per_eur`, `cash_return`, `real_drawdown`,
  `data_anomalies`, `pit_prices_eur`, el filtro `known_by`. Regla de CLAUDE.md sin cumplir.
- **D4 · Controles de calidad con información posterior** (`quality/checks.py`): bloqueos que usan la
  fecha de vuelta o la mediana de toda la serie, aplicados sin `detected_at`. El backtest ve datos
  más limpios que el sistema en vivo. Arreglo: declararlo como limpieza ex post o sensibilidad.
- **D5 · Dividendo del IBEX de 1991-2011 = media de 2011-2026** (`config/empalmes.yaml:17-21`) y meses
  de España rellenados con la RV global (`simulation/inputs.py:62`): lookahead y datos rellenos en
  las tablas S, de impacto pequeño (España 3 %). Arreglo: supuesto previo a 2011 o sensibilidad.
- Menores: rellenos (`ffill`, rentabilidad 0 en días sin barra, liquidez 0 en el Sharpe), series sin
  vintages en el empalme, lista del ITF sin `known_at`, sesgo de selección de los 5 ETF sin declarar.

## Validez del backtest

- **B1 · La orden limitada de las 11:00 deja sin validar la puerta del 2.7**: deslizamiento de 2 pb
  «de subasta de cierre» (`config/costes.yaml`), fidelidad ya a +0,17 pp con tolerancia 0,25, y el
  simulacro (unas 6 ejecuciones simuladas) no puede medir 2-5 pb con la deriva intradía. Arreglo:
  sexta ejecución sin cambios de política con el precio de apertura como aproximación y estrés de
  deslizamiento de ~10 pb; criterio de deslizamiento de §7.5 contra el precio en el envío.
- **B2 · El DSR de la Fase 1 no mide la decisión** (contrasta prima de riesgo > 0 en una mezcla
  pasiva) y su N omite el 1.4, el 1.5a y el 1.5b. Arreglo: N acumulado por pregunta (previsto para
  la Fase 3) y contraste frente a alternativas (SPA de Hansen / Reality Check).
- **B3 · Puerta de la Fase 2 relajada**: sin DSR, PBO ni walk-forward (§12); el benchmark es el propio
  sistema sin regla y la regla no actúa en 2010-2026, así que el coste no puede fallar; cinco
  ejecuciones sobre el mismo recorrido sin periodo fuera de muestra; las salidas de banda por
  debajo de 6.667 € (el tramo del titular) no se cuentan. Arreglo: declararla «aceptada por el
  titular», registrar 2.7-2.7d como familia de selección y medir frente a EUNL y un 60/40 netos.
- Menores: fiscalidad y algunos costes `verificado: false`; retención de dividendos españoles dentro
  de LYXIB no modelada; spread sin multiplicador de crisis en el simulador; robustez (costes ×2,
  +1 día, ±20 %) solo en la Fase 0; la tabla S se recalcula sola cada mes (acotada).

## Gobierno y documentos

- **G1 · Alertas sin canal**: sin SMTP, señal de vida ni copias, una congelación o el fin del
  simulacro solo quedan en la tabla `alert`.
- **G2 · La vigilancia del Risk Engine no existe en el runtime** (`config/sistema_fase1.yaml:43-47`, sin
  lector en `src/`). Arreglo: implementarla como alerta o darla de baja por escrito.
- **G3 · Faltan los límites preventivos en el propio bróker** (diseno §15.5): los pone el titular en IBKR.
- **G4 · «Al céntimo» no se mide**: la tolerancia es 1 € y el resumen del simulacro no publica la
  diferencia de caja. Arreglo: publicar la diferencia máxima.
- Menores: huella de configuración sin comparar con una aprobada; `benchmarks/` y
  `strategies/reference/` vacíos y el benchmark EUNL sin implementar; sin ADR desde la Fase 0;
  UCITS de tendencia y KID de los 5 ETF sin comprobar.
- Obsoleto: diseno §14 (decisiones 2, 5, 7, 10 y 11 ya tomadas), `config/operacion.yaml:9` y
  `config/costes.yaml` (subasta de cierre), `plan_fase2.md:297` (4σ ya decidido, opción A),
  cabeceras de planes de hito ejecutados en «pendiente de aprobación», `operacion_diaria.md`
  sin los trabajos de IBKR, `plan_fase1.md` §8 decisión 4.

## Lo que está bien

API point-in-time con `known_at ≤ as_of` y splits/dividendos ajustados al vuelo sin datos futuros;
ingesta sin sobrescritura; fórmulas de PSR, DSR, N efectivo y PBO correctas; modelo de costes
completo (mínimo de 3 €, spread por tramo, impacto, ITF); orden de las comprobaciones antes de
enviar (congelación, hombre muerto, conciliación, verificador en proceso aparte, registro duradero
antes del envío, consulta antes de reenviar); libro solo de altas; abstención ante lo que no sabe
apuntar; desviaciones declaradas con honestidad. Lo que falla es tratar «declarado» como «superado».

## Tanda A aplicada (2026-12-08, aprobada por el titular)

- O1: el envío exige la decisión del Risk Engine de la sesión anterior (`runtime/submit.py`); test
  con una señal de vida reciente sin decisión.
- O2: bloqueo consultivo de PostgreSQL para la cuenta paper (`runtime/ibkr_paper.exclusive`, test de
  integración con dos conexiones) y un solo trabajo por bróker en Dagster (`tag_concurrency_limits`).
- O3: prefijo `DU` fijo en el código (adaptador y Flex) y puertos de la cuenta real (4001/7496)
  rechazados; tests que editan `config/ibkr.yaml` y no consiguen habilitar la cuenta real.
- O5: el token Flex solo va a `*.interactivebrokers.com`; tests con dominios parecidos.
- Simulacro: una orden de estado incierto no se reenvía (congela y avisa); el resumen publica la
  mayor diferencia de caja de todas las conciliaciones (G4).
- Comentarios de la subasta de cierre corregidos en `config/operacion.yaml` y `config/costes.yaml`.
- O4 (liquidez mínima por debajo de 6.667 €) pasa a la tanda B: el gemelo de la puerta usa el mismo
  verificador, así que cambiarla altera un comportamiento validado y hay que medirlo antes.

## Tanda B, pasos 1 y 2 (2026-12-08, aprobados por el titular)

Revisión crítica del plan antes de empezar: el arreglo de D2 propuesto («recortar a ≤ día») habría
hecho abstenerse al backtest en los festivos locales; la apertura no sirve como aproximación de las
11:00 para SXRP (apertura = cierre en 1.087 de 4.278 sesiones; XEON 325, EUNL 237, 4GLD 81); la
decisión de O4 tiene que ir antes de la sexta ejecución de la puerta.

- **D3** (`tests/lookahead/test_decision_inputs.py`): dos arneses con su control de fuga.
  - Tablas PIT (recortar y envenenar, con revisiones tardías de valores pasados): `index_returns`,
    `usd_per_eur`, `cash_return`, `pit_prices_eur` y la parte de lector de `daily_sources`.
  - Mercado y libro (alterar todo lo posterior): `_etf`, `daily_sources` + `build_shapes`,
    `real_drawdown`, `data_anomalies` y el filtro `known_by` del runtime (una aportación llegada
    tarde o con fecha valor posterior no cambia el plan; llegada a tiempo, sí).
  - `load_history` (base real): toda su lectura de datos pasa por el lector PIT con la fecha de la
    decisión; fuera del lector solo el mapa de instrumentos y las sesiones bloqueadas (D4, declarado).
  - Hallazgo: `_etf` aplica también los splits POSTERIORES a la fecha y reescala los niveles pasados
    por una constante. Las formas (relativas) no cambian; test `xfail` estricto, pendiente de
    aprobación del arreglo (ignorar los splits posteriores).
  - El envenenamiento ya no altera las columnas clave numéricas (`tenor_months`).
- **D2**: la frescura usa el calendario publicado de cada bolsa (`calendar.exchange_sessions`; XETRA
  cierra además el 24 y el 31 de diciembre, comprobado en la base), no los días con precio. Tests:
  el 24-12 nadie se abstiene con o sin barras futuras; un hueco de datos se abstiene en el backtest
  igual que en producción (los dos fallan con el código anterior). Efecto en producción: el código
  anterior se habría abstenido en falso el 24 y el 31 de diciembre en las clases de XETRA.
- **D1**: medido en la base, 7 de ~23.000 cierres de los ETF del sistema difieren entre la última
  versión y lo conocido a las 23:00 UTC de su sesión. No se rehace el `Market`: un test de
  integración fija el efecto (≤ 0,1 %) y el docstring de `backtest/data.py` deja de decir que las
  decisiones no usan el `Market`.
- **Sin desplegar en Dagster** hasta «simulacro_fin»; conviene desplegarlo antes del 24-12.

## O4 medido (2026-12-08, `scripts/diagnosticos/liquidez_minima.py`, MLflow `fase2_implementacion`)

Gemelo por el circuito real, 100 € + 250 €/mes, 36 meses desde 7 inicios (2010-10 a 2022-01), con
el verificador actual y con la liquidez mínima (caja + XEON ≥ 5 %) comprobada siempre:

| | Actual | Siempre |
|---|---|---|
| Meses con veto | 0 | 20-24 (0 desde 2022-01) |
| Racha máxima de meses seguidos vetados | 0 | 13-23 |
| Patrimonio en el último veto | — | ≈ 6.600 € |
| Caja media del primer año | 26-31 % | 70-78 % |
| Operaciones en 36 meses | 21-24 | 11-12 (21 desde 2022-01) |
| Fines de mes con liquidez real < 5 % | 0-1 | 0 |

- Comprobarla siempre, tal cual, **bloquea al sistema unos dos años**. El plan compra cada mes la
  clase más atrasada con toda la caja; el veto impide esa compra, la clase sigue atrasada y el mes
  siguiente se repite. Se desbloquea al acercarse a 6.667 €, cuando el plan ya compra varias clases.
- El riesgo real que evitaría es mínimo: con el sistema actual, la liquidez real queda por debajo
  del 5 % a fin de mes solo en uno de los primeros meses (p. ej., mayo de 2014: 2,1 % con 1.120 €,
  unos 33 € por debajo). Desde que compra XEON (el objetivo es el 20 %), está entre el 17 y el 52 %.
- Observación aparte: por debajo de 6.667 € el sistema validado vende a veces 1 título (≈ 120 €)
  para reequilibrar, con la comisión mínima de 3 € (≈ 2,5 % de esa venta).

## O4 arreglado (2026-12-08, aprobado por el titular; sin activar hasta después del simulacro)

`operativa.liquidez_minima_siempre` (commit `0acdda6`):
- el plan y el motor reservan caja (además del IRPF) + monetario ≥ `min_liquidity` al dimensionar
  las compras, con la misma fórmula en el gemelo (`backtest.engine.liquidity_shortfall`);
- el envío quita títulos, de uno en uno, a las compras que con el precio límite dejarían la
  liquidez por debajo; lo mide el propio verificador;
- el verificador la comprueba siempre.

Tests: fidelidad exacta gemelo = motor con el suelo activo; sin vetos y nunca por debajo del 5 % por
el circuito real; control (verificador siempre activo sin la reserva → vetos). Diagnóstico repetido
con la variante completa («reserva»): 0 vetos y 0 fines de mes por debajo del 5 % en los 7 inicios;
operaciones 21-24 (actual 21-24); TWR anual de −0,07 a +0,26 pp frente al actual; caja media del
primer año 27-32 % (actual 26-31 %). Borrador de la sexta ejecución:
`docs/calidad/2026-12-08_preregistro_2_7e_borrador.md`.
