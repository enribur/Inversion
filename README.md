# Inversión — Sistema institucional de inversión en renta variable

Estado: **fase de diseño** (sin código todavía).

Objetivo: un sistema multiactivo integral de análisis, asignación, selección, valoración, predicción,
gestión de cartera y ejecución, empezando por un núcleo multiactivo y añadiendo después la selección de acciones. Busca una rentabilidad ajustada al riesgo superior a la de
benchmarks adecuados **solo si se demuestra estadísticamente una ventaja**. El sistema no promete
rentabilidades. Su primera obligación es preservar el capital y abstenerse cuando no hay evidencia.

## Documentación

- [`CLAUDE.md`](CLAUDE.md): reglas del proyecto.
- [`docs/diseno.md`](docs/diseno.md): documento de referencia (arquitectura, motores, datos, modelos, validación, fases, crítica).
- [`docs/plan_fase0.md`](docs/plan_fase0.md): plan de la Fase 0, fundamentos de datos multiactivo (pendiente de aprobación).
- [`docs/plan_seleccion_acciones_borrador.md`](docs/plan_seleccion_acciones_borrador.md): borrador de datos y validación para la selección de acciones (Fase 6).

## Reglas fundamentales (no negociables)

1. No inventar datos. Todo dato lleva fuente, timestamp de publicación y tipo (hecho / estimación / predicción).
2. No usar información futura en modelos históricos (point-in-time estricto).
3. No sobreoptimizar. Todo ensayo se registra; los resultados se corrigen por número de pruebas.
4. No ignorar costes: comisiones, spread, slippage, impacto, impuestos y retenciones.
5. Ninguna señal aislada controla una decisión.
6. El motor de riesgo puede vetar cualquier operación.
7. Reserva de liquidez mínima configurable, siempre respetada.
8. Abstención explícita cuando los datos o la confianza son insuficientes.
9. Ningún parámetro cambia en producción sin validación estadística y aprobación humana.
