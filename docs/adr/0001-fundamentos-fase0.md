# ADR 0001 — Fundamentos de la Fase 0 (hitos 0.1 y 0.2)

Fecha: 2026-12-01. Estado: aceptada.

## Decisiones

1. **Acceso único point-in-time.** Modelos y variables reciben una `PitView` ligada a la fecha de decisión y a las tablas declaradas; no pueden elegir otra fecha ni leer tablas no declaradas.
2. **Dos lectores equivalentes**: `FramePitReader` (Polars, investigación y tests) y `SqlPitReader` (PostgreSQL). Un test de integración exige resultados idénticos.
3. **Versiones únicas**: restricción `UNIQUE(entidad, known_at)` en todas las tablas bitemporales; el lector en memoria también rechaza versiones ambiguas.
4. **Precios sin ajustar** en la base; los ajustes por splits se aplican al vuelo solo con acciones corporativas conocidas en la fecha.
5. **Tests de no-lookahead generados desde el registro de variables**: truncamiento y envenenamiento con fechas aleatorias (hypothesis), más un meta-test que verifica que el arnés detecta una variable que se salta la API.
6. **TimescaleDB opcional en la migración**: se activa si la extensión existe (contenedor del Mac mini); el desarrollo y la CI pueden usar PostgreSQL normal o la imagen de TimescaleDB.
7. **Portabilidad**: rutas por variables de entorno, `uv.lock`, imágenes multiarquitectura. El desarrollo actual no se hace en la máquina definitiva (Mac mini).
8. **Límites de riesgo** en `config/risk_limits.yaml`, validados con Pydantic (bandas factibles, liquidez mínima) e inmutables en tiempo de ejecución. Valores provisionales del perfil moderado (−25 %) hasta la simulación de la Fase 1.

## Pendiente

- MLflow se integra en el hito 0.6 (primeros experimentos del backtester); el servicio ya está en `docker-compose.yml`.
- Dagster en el hito 0.3.
