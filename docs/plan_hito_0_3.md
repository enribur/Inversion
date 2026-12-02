# Plan del hito 0.3 — Raw inmutable, adaptadores de datos y orquestación

Estado: **aprobado por el titular (2026-12-02)**, con las opciones recomendadas del §9 (raw con los bytes
originales comprimidos, Dagster en Docker y los márgenes de `known_at` del §3). En ejecución: ver §10.
Referencias: `docs/plan_fase0.md` §3, §4, §6 y §10; `docs/diseno.md` §5.3, §5.5, §11.1 y §11.3; ADR 0001.

## 0. Objetivo y cierre

Descargar de forma reproducible, idempotente e incremental los datos de las fuentes del núcleo multiactivo
(EODHD, BCE, FRED/ALFRED, Eurostat, INE, Tesoro), guardarlos tal cual en un almacén raw inmutable y cargarlos
en las tablas bitemporales con una regla de `known_at` documentada y testeada para cada fuente. Dagster
orquesta la ingesta.

**Criterio de cierre del hito** ("ingesta completa e incremental"):
1. **Carga histórica completa** de todas las series del §3, desde el inicio disponible en cada fuente.
2. **Idempotencia**: si se repite la ingesta sobre los mismos ficheros raw, la base de datos no cambia (0 filas nuevas). Si se descarga otra vez sin cambios en origen, tampoco aparecen filas nuevas.
3. **Incremental**: un día después, la ingesta añade solo los días o periodos nuevos y las correcciones detectadas.
4. **Reproceso**: se puede borrar la base de datos de pruebas, reconstruirla solo desde raw y obtener exactamente las mismas filas.
5. Cada fuente tiene su regla de `known_at` escrita en `docs/fuentes/<fuente>.md` y un test que la verifica.
6. Informe de cobertura preliminar por fuente: primera y última fecha, huecos y número de filas. El informe de calidad completo es del hito 0.5.
7. CI en verde, sin llamadas a internet. Los tests contra las APIs reales van aparte y solo se lanzan a mano.

Fuera de este hito: series largas (French, AQR, JST, Shiller, WGC) y empalmes, que son del 0.4; acciones
españolas, ITF y cripto, del 0.4b; controles de calidad completos, del 0.5.

---

## 1. Almacén raw inmutable (`src/inversion/raw/`)

- **Qué se guarda**: los bytes originales de cada respuesta (JSON, CSV, XML o Excel), comprimidos con zstd, sin
  convertir a Parquet. Así se puede reprocesar con otro parser y demostrar qué devolvió la fuente. Esto se aparta
  ligeramente del plan de la Fase 0, que decía "Parquet + hash": Parquet queda para la capa de investigación
  (DuckDB), no para el raw. **Decisión 1**.
- **Ruta**: `$INVERSION_DATA_DIR/raw/<proveedor>/<dataset>/<sha[:2]>/<sha256>.<ext>.zst`, fuera del repositorio.
  La ruta depende solo del contenido, así que un contenido repetido se guarda una sola vez.
- **Inmutable**: se escribe una sola vez (fichero temporal y renombrado atómico) y queda en modo de solo lectura
  (0444). Un fichero que ya existe con el mismo hash no se reescribe.
- **Manifiesto** en la tabla `raw_file`, **una fila por descarga** aunque el contenido se repita. Así el reproceso
  sigue el orden real de llegada y reconstruye las mismas versiones. Campos: proveedor, dataset, endpoint, parámetros, instante de descarga, SHA-256, tamaño,
  tipo de contenido, estado HTTP y licencia. **Las claves de API se eliminan de la URL y de los parámetros antes de
  guardarlos**, y hay un test que lo comprueba.
- **Verificación**: la función `verify_raw()` recalcula los hashes y avisa de ficheros alterados o perdidos. Los
  ficheros raw entran en la copia de seguridad de `INVERSION_DATA_DIR`.

## 2. Interfaces y adaptadores (`src/inversion/providers/`, `src/inversion/ingest/`)

Cada adaptador separa tres pasos, que se testean por separado:

1. **`fetch`**: petición HTTP, guardado en raw y devolución de un `RawRef`. Usa `httpx` con reintentos y espera
   exponencial (`tenacity`), un límite de peticiones por proveedor configurable y un `User-Agent` genérico, sin
   datos personales.
2. **`parse`**: función pura de bytes raw a DataFrame de Polars normalizado. No toca la red ni la base de datos.
3. **`load`**: aplica la regla de `known_at`, valida el esquema con Pandera y hace una carga bitemporal con
   `INSERT … ON CONFLICT (entidad, known_at) DO NOTHING`.

Interfaz: en lugar de un `Protocol` por tipo de dato (`PriceProvider`, `FxProvider`…, plan de la Fase 0 §4),
se usa **una interfaz común por dataset** (`DatasetAdapter`: `request`, `transform` y la tabla destino). El tipo de
dato lo fija la tabla destino. El resultado es el mismo (cambiar de proveedor no toca los motores) con menos
código repetido. Los fondos (`nav_daily`) siguen sin adaptador, porque la decisión del titular es usar solo ETFs,
ETCs y ETPs.

**Correcciones**: cada ingesta incremental vuelve a pedir una ventana reciente configurable (por defecto, 10 días
hábiles para precios y los 24 últimos meses para macro). Si un valor ya cargado llega distinto, se inserta una
fila nueva con `known_at` = instante de la descarga, se registra un `quality_event` y nunca se hace `UPDATE`. Así
es como el sistema "aprende" en la base de datos que la fuente revisó un dato.

**Configuración** (YAML y Pydantic):
- `config/providers.yaml`: proveedor activo por tipo de dato, URLs base, límites de peticiones, ventanas de
  corrección y márgenes de `known_at`.
- `config/series.yaml`: series que se descargan (código propio → código de la fuente, unidad, frecuencia y regla de
  `known_at`).
- `config/instruments.yaml`: instrumentos candidatos (ISIN, bolsa y símbolo EODHD). Los datos del KID (TER,
  domicilio, UCITS, política de distribución, fecha de lanzamiento) **los verifica el titular a mano en el KID**;
  hasta entonces se cargan con `naturaleza = estimacion`.

## 3. Fuentes, series y regla de `known_at`

La regla general (`docs/diseno.md` §5.3) es: `known_at` = el momento en que el dato se hizo público. Si solo se
conoce la fecha, se aplica un retraso conservador. Los márgenes se configuran en `providers.yaml`; estos son los
valores iniciales propuestos.

| Fuente | Series del hito | `known_at` propuesto | Marca |
|---|---|---|---|
| **BCE** (Data Portal, API SDMX en CSV, sin clave) | Tipos de cambio de referencia EUR/USD, GBP, JPY y CHF; €STR (desde 2019) y su serie previa (pre-€STR) para empalmar con la EONIA; curva cupón cero del área euro (AAA y todos los emisores) a 3M, 6M, 1A, 2A, 3A, 5A, 7A, 10A, 20A y 30A (desde 2004) | Tipos de cambio: día T a las 16:00 de Fráncfort más 1 h. €STR del día T: T+1 hábil a las 08:00 de Fráncfort más 1 h. Curvas: T+1 hábil a las 12:00 de Fráncfort | `hecho` |
| **FRED/ALFRED** (clave gratuita) | IPC de EE. UU., producción industrial, paro, PIB, tipo de los fondos federales, T-bill a 3 meses y bono a 10 años de EE. UU. Para las series revisables se descargan **todos los vintages** | Inicio del vintage (`realtime_start`) más una hora de publicación conservadora por serie (por defecto, el final del día en Nueva York) | `hecho` |
| **Eurostat** (API SDMX, sin clave) | IPCA mensual (índice) de la zona euro y de España, tasa de paro mensual y PIB trimestral | Eurostat no ofrece vintages completos. En la carga histórica: fin del periodo + retraso conservador por serie (IPCA: + 25 días; paro: + 40; PIB: + 75). Desde el primer día de ingesta diaria: el instante real de la descarga | Histórico: `pit_aproximado` |
| **INE** (API JSON Tempus3, sin clave) | IPC general de España (índice y tasa anual). El IPCA de España ya llega por Eurostat | Igual que Eurostat: retraso conservador en el histórico (fin de mes + 17 días) e instante real de descarga en adelante | Histórico: `pit_aproximado` |
| **Banco de España** (en lugar del Tesoro, ver `docs/fuentes/bde.md`) | Tipo marginal de las subastas de Letras a 3, 6, 9, 12 y 18 meses | Fin del día de emisión (la subasta es anterior) | `hecho` |
| **EODHD** (de pago) | Lista de símbolos por bolsa (Xetra, LSE, Euronext, SIX, Borsa Italiana, BME), **incluidos los deslistados**; precios diarios OHLCV de los candidatos; dividendos y distribuciones; splits; niveles de índices disponibles (IBEX 35 y otros que cubra la licencia) | Precios: cierre de la bolsa (calendario y hora local) más un margen configurable (por defecto, 3 h). Dividendos: fecha de anuncio si existe; si no, la fecha ex menos 0 días, que es conservador porque no permite actuar antes. Splits: fecha ex | `hecho` |

**Cota de la descarga**: un dato nuevo nunca recibe un `known_at` posterior al instante en que lo descargamos, porque
en ese momento ya estaba publicado: `known_at = min(regla, descarga)`.

**Por qué el margen se aplica igual en el histórico que en la ingesta diaria**: si el histórico usara "cierre +
3 h" y la ingesta diaria usara "instante de descarga", el backtest y la operativa real verían el mercado con
retrasos distintos. Se usa la misma regla en los dos casos, y las correcciones posteriores llevan su propio
`known_at`.

## 4. Riesgos y posibles sesgos (lo digo antes de empezar)

1. **Precios "sin ajustar" de EODHD**: hay que comprobar con datos reales si su `close` viene ajustado por splits.
   Si es así, se reconstruye el precio bruto con los splits y se compara con un cierre oficial de muestra. Si no se
   puede garantizar, el precio no se marca como bruto y se documenta. Hasta tener la suscripción no lo sé.
2. **Supervivencia en ETFs**: `instruments.yaml` es una lista elegida hoy, y eso es exactamente el sesgo que prohíbe
   el plan (§6). En este hito se descargan también los ETFs **deslistados** de las bolsas europeas que EODHD
   liste, para que el universo pueda definirse con criterios aplicados en cada fecha (hito 0.8). Si EODHD no tiene
   buena cobertura de deslistados, el informe lo dirá explícitamente.
3. **Historia sin vintages** (Eurostat e INE): el histórico refleja los datos revisados de hoy. Por eso se marca
   `pit_aproximado` con retrasos conservadores. Las variables que dependan de esas series heredan la marca.
4. **Licencias**: los niveles de índices como MSCI pueden no estar incluidos o no poder almacenarse. Se confirma con
   las condiciones del plan de EODHD antes de descargar en masa. Los datos con licencia nunca van a git.
5. **Fixtures de test**: se construyen con valores sintéticos en el formato exacto de cada API (basado en la
   documentación pública y en una respuesta real anonimizada cuando la tengamos). Nunca se usan como datos del
   sistema.

## 5. Orquestación con Dagster (`src/inversion/orchestration/`)

- **Assets** por fuente y dataset: `raw_<fuente>_<dataset>` → `<tabla>` (por ejemplo,
  `raw_ecb_fx` → `fx_rate_daily`). Los precios se particionan por día; macro y curvas, por serie.
- **Programaciones** (hora de Madrid, días hábiles): BCE a las 17:30 (tipos de cambio) y a las 13:30 (curvas y
  €STR); EODHD a las 23:00, después del cierre europeo y con margen; FRED, Eurostat e INE a las 07:00. El horario
  concreto se ajusta con el calendario de publicaciones de cada fuente.
- **Fallos**: si una fuente falla, no se para el resto. El asset queda marcado como desactualizado, se registra el
  error y los motores se abstendrán más adelante si los datos superan su antigüedad máxima (`docs/diseno.md`
  §11.3).
- **Despliegue**: dos servicios nuevos en `docker-compose.yml` (`dagster-webserver` en `127.0.0.1:3000` y
  `dagster-daemon`), con una imagen propia arm64 construida con uv a partir de `uv.lock`. El historial de Dagster
  se guarda en una base de datos `dagster` del mismo PostgreSQL. Los contenedores usan `restart: unless-stopped`,
  como los demás. **Decisión 2**: la alternativa es lanzarlos con launchd fuera de Docker; la propuesta es Docker,
  para tener un solo mecanismo de arranque.

## 6. Cambios de esquema (migración 0003)

- `raw_file`: añadir `size_bytes`, `content_type`, `http_status` y `compression`.
- `raw_file`: una fila por descarga (se elimina la unicidad del hash) y columna `dataset`.
- **Sin hypertables todavía**: con unas decenas de ETFs el volumen es pequeño. Se activan en la Fase 6, cuando
  entren las acciones, o antes si las consultas lo piden.

## 7. Tests

| Tipo | Qué comprueba |
|---|---|
| Unitarios de `parse` | Cada parser con fixtures en el formato real: tipos, unidades, fechas y valores especiales (por ejemplo, "NaN" o "." en FRED) |
| Regla de `known_at` (no-lookahead de la ingesta) | Para cada fuente y serie: `known_at` ≥ instante de publicación esperado y ≥ cierre de `valid_from`; nunca un `known_at` anterior al dato. Con hypothesis sobre fechas aleatorias, fines de semana, festivos y cambios de horario |
| Raw | Escritura atómica, inmutabilidad, deduplicación por hash, `verify_raw` detecta alteraciones y **ninguna clave de API llega al manifiesto ni al disco** |
| Idempotencia y correcciones (integración, base de pruebas) | Dos ingestas iguales → 0 filas nuevas. Un valor corregido → fila nueva con un `known_at` posterior y un `quality_event`. Reconstrucción desde raw → filas idénticas |
| Adaptadores HTTP | Con `httpx.MockTransport` (respuestas simuladas): reintentos, límite de peticiones, paginación y errores 4xx y 5xx |
| En vivo (`-m live`, fuera de la CI) | Una petición real por fuente para detectar cambios de formato. Se lanza a mano o desde Dagster una vez por semana |
| Dagster | Las definiciones cargan y cada asset se materializa con recursos simulados |

## 8. Orden de trabajo

Primero se construye todo lo que no necesita claves, para validar la cadena completa con una fuente gratuita:

| Paso | Contenido | Necesita |
|---|---|---|
| 0.3a | Almacén raw, cliente HTTP, interfaces, configuración YAML y migración 0003 | — |
| 0.3b | **BCE** de principio a fin (tipos de cambio, €STR y curvas): primera fuente real | — |
| 0.3c | Dagster: assets del BCE, programación y servicios en Docker | — |
| 0.3d | Eurostat e INE | — |
| 0.3e | FRED/ALFRED con vintages | Clave FRED (gratuita) |
| 0.3f | EODHD: símbolos (con deslistados), precios, dividendos, splits e índices; comprobación del ajuste por splits | Suscripción y clave de EODHD |
| 0.3g | Tesoro (o Banco de España) | Revisión de las condiciones de uso |
| 0.3h | **Hecho** (2026-12-02) | Informe de cobertura completo con FRED y EODHD (`docs/calidad/2026-12-02_cobertura.md`), `docs/fuentes/*.md`, ADR 0002 con adendas y guía de instalación |

Cada paso termina con sus tests en verde y un commit.

**Dependencias nuevas**: `httpx`, `zstandard`, `dagster`, `dagster-webserver`, `dagster-postgres` y `fastexcel`
(Excel del Tesoro, si hace falta). Los reintentos se implementan en el propio cliente y los tests usan el
`MockTransport` de httpx, así que no hacen falta `tenacity` ni `respx`.

## 9. Qué necesito de ti

**Decisiones**
1. Raw con los **bytes originales comprimidos** en lugar de Parquet (§1). Recomendado: sí.
2. Dagster **en Docker** junto al resto de servicios (§5). Recomendado: sí.
3. Los márgenes de `known_at` del §3 como valores iniciales: son configurables y quedan documentados.

**Acciones tuyas (cuando lleguemos al paso)**
- **Clave de FRED** (gratuita, en fred.stlouisfed.org): la pegas tú en `.env`, nunca en el chat.
- **Suscripción a EODHD**: el plan mensual más barato que incluya las bolsas europeas, los ETFs y los índices, para
  comprobar la cobertura antes de pasar al anual. Revisa en sus condiciones si permite guardar el histórico en
  local para uso personal.
- **Verificación de los KID** de los instrumentos candidatos cuando propongamos `instruments.yaml`.

## 10. Progreso

| Paso | Estado | Notas |
|---|---|---|
| 0.3a | Hecho (2026-12-02) | Almacén raw, manifiesto, `verify_raw`, cliente HTTP, cargador bitemporal con correcciones, migración 0003 y línea de comandos (`python -m inversion.ingest.cli`) |
| 0.3b | Hecho (2026-12-02) | BCE: tipos de cambio, €STR, EONIA y curvas. Carga real completa e idempotente. Ver `docs/fuentes/ecb.md` |
| 0.3c | Hecho (2026-12-02) | Dagster en Docker (`dagster-webserver` en `127.0.0.1:3000` y `dagster-daemon`), historial en la base `dagster`, un asset por dataset del BCE y dos programaciones. Materialización real comprobada desde el contenedor |
| 0.3d | Hecho (2026-12-02) | Eurostat (IPCA, paro y PIB de la zona euro y España) e INE (IPC). Carga real completa e idempotente. Eurostat e INE cambiaron series en 2026: ver `docs/fuentes/eurostat.md` y `docs/fuentes/ine.md`. El `known_at` de un dato nuevo queda acotado por el instante de descarga |
| 0.3e | **Hecho** (2026-12-02) | ALFRED con todos los vintages para mensuales y trimestrales (`load_vintages`). **Desviación**: las diarias (DTB3, DGS10) superan el límite de 2.000 vintages por petición de la API y se cargan sin vintages en modo histórico (+4 días hábiles, `pit_aproximado`; después, hora de descarga). Medido: no se revisan en la práctica. Unas 99.000 filas, idempotente. Ver `docs/fuentes/fred.md` |
| 0.3f | **Hecho** (2026-12-02) | 13.459 instrumentos (ETFs/ETCs de 8 bolsas europeas y acciones de Madrid, activos y deslistados), 22,2 millones de precios sin ajustar, 80.666 dividendos, 755 splits y 4 índices. 0 fallos; idempotente; raw verificado (40.576 ficheros). Errores del proveedor tratados (sesiones sin cerrar, fecha cero de Unix). Ver `docs/fuentes/eodhd.md` |
| 0.3g | Hecho (2026-12-02) | Letras del Tesoro desde el **Banco de España** (tipo marginal por plazo, 1987-2026), la alternativa que preveía el plan: el Excel del Tesoro tiene años erróneos y no incluye 2026. Ver `docs/fuentes/bde.md` |
| 0.3h | En parte | Informe de cobertura preliminar (`docs/calidad/2026-12-02_cobertura.md`), `docs/fuentes/*.md`, ADR 0002 y guía de instalación. Falta completar con FRED y EODHD |

## 11. Diseño detallado del paso 0.3f (EODHD), aprobado el 2026-12-02 (decisiones A y B: las propuestas)

### 11.1 Lo comprobado con la suscripción (2026-12-02)

| Pregunta | Respuesta |
|---|---|
| ¿El `close` viene ajustado por splits? | **No.** Apple: 499,23 el 28-08-2020 y 129,04 el 31-08-2020 (split 4:1). El ajustado va aparte (`adjusted_close`), que no se guarda como hecho: se recalcula con splits y dividendos. Riesgo §4.1 resuelto |
| ¿Hay deslistados? | Sí. Acciones de Madrid: 131 (Popular, Abengoa, Bankia, Abertis…). ETFs: 880 en Xetra y 1.157 en Londres |
| ¿Hay precios de deslistados? | Sí, pero **Popular termina en 0,317 € y se repite con volumen 0** hasta el 13-06-2017. En la realidad se amortizó a 0 €. También hay filas de relleno con volumen 0 en festivos (01-01) |
| ¿Dividendos y splits? | Sí. Los dividendos traen a veces la fecha de anuncio. Las ampliaciones liberadas (scrip) aparecen como splits pequeños (Santander 66/65 en 2011) |
| ¿Índices? | Niveles de precio, p. ej. IBEX 35 desde 1991 |
| ¿Composición histórica de índices? | **No**: la API devuelve 403. Requiere el plan de Fundamentales (59,99 €/mes) |
| ¿Borsa Italiana? | No aparece en la lista de bolsas con el código MI; se comprobará al cargar |

### 11.2 Qué se descarga

1. **Listas de símbolos** (activos y deslistados) de Xetra, Londres, Madrid, París, Ámsterdam, Bruselas, Lisboa y
   SIX. Una petición por bolsa y estado; raw tal cual.
2. **Precios diarios, dividendos y splits** de: todos los **ETFs y ETCs** (activos y deslistados) de esas bolsas,
   unos 12.000, y todas las **acciones de Madrid** (activas y deslistadas), unas 370. Son unas 37.000 llamadas en
   la carga inicial (3 por instrumento), un día del límite diario de 100.000. Después, una llamada masiva por bolsa
   y día (`eod-bulk-last-day`). Las acciones de EE. UU. y del resto de Europa quedan para el hito del universo de
   acciones.
3. **Niveles de índices**: IBEX 35 y los índices de referencia de los ETFs que cubra el plan.

Descargar **todos** los ETFs, y no una lista de candidatos elegida hoy, es lo que evita el sesgo de supervivencia
del §4.2: el universo se filtrará en cada fecha con criterios aplicados entonces (hito 0.8).

### 11.3 Cómo se guarda

- **Instrumento = cotización** (símbolo en una bolsa): una fila en `instrument`, su símbolo EODHD en
  `instrument_identifier_map` y su ISIN, bolsa, nombre, tipo y moneda en `instrument_attribute_history`. El mismo
  ISIN en dos bolsas son dos instrumentos, enlazados por el ISIN. Los datos del KID (TER, UCITS, etc.) siguen
  pendientes de verificar a mano (`naturaleza = estimacion` hasta entonces).
- **Deslistado**: si un símbolo aparece en la lista de deslistados, se guarda una versión nueva de sus atributos con
  `close_date` = último día con volumen > 0, y `known_at` = la descarga en la que lo vimos deslistado (en el
  histórico, `close_date` + margen y `pit_aproximado`).
- **Precios** (`price_daily`): `close` sin ajustar, en la moneda de cotización. `known_at` = cierre de la bolsa (hora
  local) + 3 h. **Las filas de relleno** (volumen 0 y O = H = L = C) se guardan con la marca `sospechoso` y la nota
  "sin negociación", para que nadie las use como precio negociable.
- **Dividendos** (`distribution`): `known_at` = fecha de anuncio a las 23:59 si existe; si no, el día ex a las
  00:00 (no permite actuar antes). Importe sin ajustar (`unadjustedValue`).
- **Splits** (`corporate_action`, tipo `split`, `ratio` = acciones nuevas por antigua): `known_at` = día ex a las
  00:00. Los splits pequeños (ratio < 1,25) se guardan como tipo `scrip` para no confundirlos.
- **Calendario por bolsa**: en este paso solo se usa la hora de cierre de cada bolsa (Xetra 17:30, Londres 16:30,
  Euronext y Madrid 17:30, SIX 17:30, hora local). Los festivos los marca el propio dato (no hay fila); el
  calendario completo de cada bolsa se hace en el hito 0.8.

### 11.4 Lo que NO resuelve este paso (sesgo, lo digo antes)

- **Rentabilidad de deslistado**: EODHD no da el valor final real (Popular: 0 €). El backtest tendrá que aplicar una
  regla de deslistado (p. ej., la última cotización con volumen y, si fue por quiebra o resolución, −100 %). Se
  registrará en el hito del backtester. Aquí solo se marcan las colas de relleno.
- **Composición histórica de índices**: sin ella no hay universo de **acciones** libre de supervivencia (ver la
  decisión B).

### 11.5 Decisiones que necesito

- **A. Alcance de la descarga**: todos los ETFs/ETCs de las bolsas europeas citadas + acciones de Madrid
  (propuesta), o solo una lista corta de candidatos (más rápido, pero con sesgo de supervivencia).
- **B. Composición histórica de índices**: (1) no pagar ahora y dejar las acciones (salvo Madrid, que se cubre con
  los deslistados) para cuando lleguemos a la Fase 6; (2) pasar un mes al plan Todo en uno (99,99 €), que incluye
  precios y Fundamentales; o (3) buscar otra fuente. Propuesta: **(1)**, porque las primeras fases trabajan con
  ETFs.

### 11.6 Pasos y tests

1. Migración 0004 si hace falta (índices de `instrument_identifier_map` por proveedor y símbolo).
2. Adaptador de listas de símbolos y alta de instrumentos (tests con fixtures sintéticas: alta, deslistado,
   idempotencia, mismo ISIN en dos bolsas).
3. Adaptadores de precios, dividendos y splits (tests: `close` sin ajustar, filas de relleno `sospechoso`, scrip
   frente a split, `known_at` por bolsa con cambio de hora).
4. Test de no-lookahead para cada regla: precio, dividendo, split y deslistado.
5. Test en vivo: el split de Apple de 2020 y el de un ETF europeo, y comparación de un cierre con un dato oficial.
6. Carga inicial completa, verificación del raw e informe de cobertura con la sección de deslistados.
7. Programación en Dagster a las 23:00 (hora de Madrid), días hábiles.

### Estado del cierre del hito 0.3 (2026-12-02)

| Criterio (§0) | Estado |
|---|---|
| 1. Carga histórica completa | Hecho en todas las fuentes. El Tesoro se sustituyó por el Banco de España (0.3g) |
| 2. Idempotencia | Hecho: segunda pasada sin filas nuevas en todas las fuentes |
| 3. Incremental | Hecho. BCE, Eurostat, INE y BdE con la ingesta diaria. FRED y EODHD lanzados a mano el 2026-12-02: FRED sin filas nuevas ni `known_at` futuros; EODHD (29.039 datasets) solo 5 correcciones del proveedor, con `known_at` = descarga, ninguna fila de la sesión abierta |
| 4. Reproceso desde raw | Hecho: tests de integración por fuente; la base de datos coincide con un reproceso con el código actual (las filas erróneas retiradas también se filtran al reprocesar) |
| 5. Regla de `known_at` documentada y testeada | Hecho: `docs/fuentes/*.md` y `tests/lookahead/` |
| 6. Informe de cobertura | Hecho |
| 7. CI en verde sin internet | Hecho |

**Hito 0.3 cerrado** (2026-12-02). Incidencia en la comprobación: la ejecución de EODHD falló al final, en los índices,
porque el contenedor de Dagster tenía el código anterior a la bolsa `FX` (oro y cripto, hito 0.4) y la configuración
nueva. Se reconstruyeron los contenedores; **cada cambio de código exige reconstruirlos** (`docker compose up -d
--build dagster-webserver dagster-daemon`).
