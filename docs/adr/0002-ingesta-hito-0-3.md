# ADR 0002 — Ingesta de datos (hito 0.3)

Fecha: 2026-12-02. Estado: aceptada (pendiente de completar EODHD; FRED validado con datos reales el 2026-12-02).

## Decisiones

1. **Raw inmutable con los bytes originales** comprimidos con zstd y direccionados por contenido
   (`<proveedor>/<dataset>/<sha[:2]>/<sha256>.<ext>.zst`, solo lectura). Parquet queda para la capa de investigación.
2. **Manifiesto con una fila por descarga** (`raw_file`), aunque el contenido se repita. El reproceso recorre las
   descargas en orden de llegada y reconstruye exactamente las mismas versiones (hay un test que lo comprueba).
3. **Secretos**: las claves de API se eliminan de URLs, parámetros guardados, mensajes de error y logs (el logger de
   httpx se sube a WARNING) y no aparecen en la representación de los adaptadores.
4. **Una interfaz por dataset** (`DatasetAdapter`: `request` sin red y `transform` puro), en lugar de un `Protocol`
   por tipo de dato. El tipo lo fija la tabla destino.
5. **Carga bitemporal sin `UPDATE`**:
   - Hecho nuevo: `known_at = min(regla de la fuente, instante de descarga)`. La regla es una cota conservadora y la
     descarga una cota exacta.
   - Valor cambiado: versión nueva con `known_at` = descarga y un `quality_event` (`correccion_fuente`).
   - Fuentes sin vintages (Eurostat, INE): la carga histórica queda `pit_aproximado`; desde la primera ingesta diaria,
     el sistema acumula sus propios vintages.
   - Fuentes con vintages (ALFRED): `load_vintages`. Cada versión trae su `known_at`, las reescrituras de la fuente se
     registran como `vintage_reescrito` y los vintages aún no conocidos se difieren.
6. **Reglas de `known_at` por fuente** en `ingest/known_at.py`, documentadas en `docs/fuentes/` y con tests de
   no-lookahead (hypothesis). Calendario TARGET implementado desde 2002; antes falla en lugar de suponer.
7. **Abstención explícita**: sin clave, una fuente no descarga nada y lo dice. Su programación de Dagster arranca
   en pausa.
8. **Dagster en Docker**, con imagen propia desde `uv.lock` e historial en la base `dagster`. Un asset por dataset,
   independientes entre sí, y programaciones en hora de Madrid tras la publicación de cada fuente.
9. **Letras del Tesoro desde el Banco de España** en lugar del Excel del Tesoro (años erróneos, sin 2026); el Excel
   queda para contraste.

## Consecuencias

- Las series de Eurostat e INE anteriores al 02-12-2026 son `pit_aproximado`: las señales que dependan de su fecha
  exacta de publicación deben validarse con un umbral más exigente o usar vintages de ALFRED cuando existan.
- Los cambios de series de las fuentes (COICOP 2018, base 2025, EA21) hacen fallar el adaptador de forma visible, sin
  cargar nada; hay que actualizar `config/series.yaml`.
- Cada cambio de código exige reconstruir la imagen de Dagster.

## Adenda (2026-12-02): series diarias de FRED sin vintages

La API de ALFRED limita a 2.000 las fechas de vintage por petición. DTB3 y DGS10 tienen más de 5.000. Se descartó
trocear la ventana de tiempo real (ALFRED recorta `realtime_start` al inicio de cada ventana y generaría versiones
falsas). Las series diarias se cargan sin vintages, en el modo histórico ya usado por Eurostat e INE: regla
conservadora (+4 días hábiles, medida sobre ALFRED) y `pit_aproximado` en la carga inicial; hora de descarga
después. Coste: se pierden 3 revisiones de 0,01 puntos en 2.000 datos, irrelevante para el horizonte del sistema.

## Adenda (2026-12-02): EODHD (paso 0.3f)

Decisiones aprobadas por el titular (plan 0.3 §11.5):

- **Alcance**: todos los ETFs y ETCs (activos y deslistados) de Xetra, Londres, Euronext (París, Ámsterdam,
  Bruselas, Lisboa) y SIX, y todas las acciones de Madrid. Unos 13.500 instrumentos. Se descarta una lista corta de
  candidatos porque introduciría sesgo de supervivencia.
- **Composición histórica de índices**: no está en el plan EOD Historical (403); se pospone a la Fase 6, que prevé
  otra combinación de datos (Sharadar + EODHD).

Decisiones de diseño:

- **Instrumento = cotización**. El mismo ISIN en varias bolsas son varios instrumentos enlazados por el ISIN.
- **El estado de deslistado lo decide la lista de activos** (desaparecer de ella), no la de deslistados, que a veces
  repite símbolos activos o reutilizados. Protección ante listas truncadas (> 10 % y > 25 símbolos que faltan).
- **Atributos históricos deducidos** (`pit_aproximado`) para que las consultas PIT del pasado vean el instrumento,
  y **fecha de cierre** deducida de la última sesión con negociación. Las versiones posteriores se corrigen con una
  versión nueva, nunca con UPDATE.
- **Filas sin negociación** en `cuarentena` (en lugar de una marca nueva `sospechoso`).
- **Ingesta en paralelo** (6 hilos) con un intervalo mínimo global en el cliente HTTP, seguro con varios hilos. La
  carga en base de datos sigue serializada por tabla con un bloqueo consultivo.
- Migración 0004: `listing_status` en `instrument_attribute_history` e índices de búsqueda por símbolo y PIT de
  dividendos y eventos corporativos.
