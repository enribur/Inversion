# Sistema de inversión en renta variable — reglas del proyecto

## Objetivo
Sistema personal para hacer crecer mi patrimonio a largo plazo según un nivel de riesgo definido, maximizando la rentabilidad ajustada al riesgo y protegiendo el capital. Horizonte de meses a años. No es day trading.

## Universo
EE. UU., España (banda configurable del 0–15 % de la renta variable, objetivo 10 %; el titular fija el peso a partir de una recomendación trimestral con criterios objetivos, docs/plan_fase1_borrador.md §2.7), Europa, Reino Unido, Japón y emergentes. Ampliar mercados sólo cuando haya datos fiables.
Criptomonedas: bloque aparte con límite de riesgo propio, en una fase posterior al núcleo de acciones (docs/diseno.md §17).
Bloques discrecionales del titular: valores españoles y criptomonedas (ETPs con respaldo físico), elegidos por el titular, con riesgo, costes y fiscalidad controlados por el sistema; el sistema no recomienda valores en ellos hasta validar sus motores (docs/diseno.md §19).
Sistema multiactivo: una capa de asignación reparte el riesgo entre renta variable, bonos, oro, liquidez remunerada, seguimiento de tendencia y criptomonedas, con bandas por clase (docs/diseno.md §18).

## Documento de referencia
docs/diseno.md define arquitectura, motores, validación y fases. Consúltalo antes de diseñar cualquier módulo.

## Reglas innegociables
- Datos point-in-time: cada registro con `valid_from` y `known_at`. Ningún modelo usa datos posteriores a su fecha de decisión.
- Universo con empresas deslistadas y composición histórica de índices: sin survivorship bias.
- Separar siempre hechos, estimaciones y predicciones.
- No inventar datos. Si faltan, el sistema se abstiene.
- Costes reales en todo backtest: comisión, spread, slippage, impacto de mercado, impuesto del 0,2 % en compras de españolas > 1.000 M€ y retenciones de dividendos.
- Cada experimento se registra (MLflow) y cuenta para el Deflated Sharpe.
- Ninguna señal controla sola una decisión. El Risk Engine puede vetar cualquier operación.
- Liquidez mínima configurable siempre.
- Ningún parámetro cambia automáticamente sin validación estadística.
- Nada de dinero real hasta superar las puertas de cada fase. Ejecución sólo en paper trading hasta la Fase 5.

## Stack
Python 3.12, uv, PostgreSQL + TimescaleDB, Parquet/DuckDB, Polars/pandas, scikit-learn, LightGBM, cvxpy, vectorbt para investigación y backtester event-driven propio para validación, Dagster, Pandera, MLflow, Streamlit, Docker.

## Forma de trabajar
- Antes de escribir código, propón un plan y espera mi aprobación.
- Avanza por fases; no empieces una fase sin cerrar la anterior.
- Tests en todo, incluido un test de no-lookahead para cada variable.
- Sé crítico: si algo puede ser sobreajuste o sesgo, dilo.
- Comunícate en español.

## Skills
Las skills instaladas son apoyo, no fuente de decisiones. Cualquier salida de una skill pasa por el scoring, el Risk Engine y la validación del proyecto.
