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
| 0.3h | Informe de cobertura preliminar, `docs/fuentes/*.md`, ADR 0002 y actualización de la guía de instalación | — |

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
| 0.3f | Pendiente de la suscripción a EODHD | |
| 0.3g | Hecho (2026-12-02) | Letras del Tesoro desde el **Banco de España** (tipo marginal por plazo, 1987-2026), la alternativa que preveía el plan: el Excel del Tesoro tiene años erróneos y no incluye 2026. Ver `docs/fuentes/bde.md` |
| 0.3h | En parte | Informe de cobertura preliminar (`docs/calidad/2026-12-02_cobertura.md`), `docs/fuentes/*.md`, ADR 0002 y guía de instalación. Falta completar con FRED y EODHD |
