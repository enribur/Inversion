# Plan del hito 0.5: controles de calidad e informes

Estado: **hecho** (2026-12-02). El titular pidió avanzar sin esperar aprobación paso a paso; el alcance es el de
`plan_fase0.md` §5. Cierre: **informe de calidad por fuente**.

## Diseño

- **Incidencias en una tabla propia** (`quality_issue`, migración 0006): control, tabla, entidad, fecha del dato,
  gravedad (`aviso` | `bloqueo`), detalle y fecha de detección. Clave única (control, tabla, entidad, fecha): los
  controles se pueden repetir sin duplicar.
- **No se crean versiones nuevas en cuarentena**: una versión con `known_at` de hoy no protegería un backtest de
  2015, que seguiría viendo el dato malo como bueno. El backtester (0.6) excluye los datos con incidencias de
  `bloqueo` en cualquier fecha, y así lo hará también cualquier modelo.
- Los controles son SQL sobre las tablas bitemporales (versión vigente de cada dato) y se ejecutan con
  `uv run python -m inversion.quality.checks`, que también escribe el informe.

## Controles

| Nivel | Control | Gravedad |
|---|---|---|
| Temporal | `known_at` anterior a la fecha del dato (precios, índices, divisas) | bloqueo |
| Precios | OHLC incoherente: máximo < mínimo, cierre fuera de [mínimo, máximo], precio ≤ 0 | bloqueo si máximo < mínimo; aviso si el cierre se sale menos de un 1 % |
| Precios | Salto diario con \|z robusto\| > 8 sin split ni distribución en ±3 días | bloqueo si \|log\| > 0,5; si no, aviso |
| Precios | Mes con ≥ 50 % de cierres fuera de [mínimo, máximo] (cierre ajustado de EODHD) | bloqueo (todo el mes) |
| Precios | Episodio de ≤ 30 días en otra unidad (salto de factor 100 que revierte, peniques/libras) | bloqueo (todo el episodio) |
| Precios | Precio congelado: ≥ 10 sesiones seguidas con el mismo cierre y volumen > 0 | aviso |
| Precios | Hueco de más de 10 días naturales entre sesiones válidas de un instrumento activo | aviso |
| Distribuciones | ETF de distribución sin ninguna distribución en sus primeros 3 años | aviso |
| Índices y divisas | Salto diario > 15 % (índices) o > 8 % (divisas) | aviso |
| Curvas | Variación diaria > 100 pb en un plazo | aviso |
| Reconciliación | S&P 500: media mensual de EODHD frente a Shiller; Bund 2 años frente a la curva AAA del BCE; mercado de EE. UU. de French frente a S&P 500 TR | informe |

Umbrales fijos y declarados aquí; no se ajustan a la vista de los resultados.

**Corrección tras la primera ejecución** (2026-12-02): el control de saltos marcaba 43.478 sesiones, 10.500 de
ellas con variaciones de menos del 3 %. Causa: en ETFs poco negociados la mayoría de los días el cierre no se mueve
y el MAD se hunde. Se corrige la **definición** (escala calculada con los días con variación; ningún salto de menos
del 1 % se bloquea), no el umbral de 8.
Tras la corrección quedaban 31.718 sesiones, casi todas con movimientos del 5-20 % en ETFs poco negociados cuyo
precio se pone al día tras varios días sin moverse: movimientos reales. Bloquearlos quitaría volatilidad a los
backtests (el sesgo peligroso), así que solo se bloquea un salto de |log| > 0,5; el resto queda como aviso.

**Controles añadidos tras leer los resultados** (no son umbrales retocados, son defectos nuevos):
- *Cierre ajustado*: en 363 instrumentos EODHD da (hasta 2020) el cierre ajustado con máximo y mínimo sin ajustar.
- *Episodios en otra unidad*: bloquear solo el día del salto no basta si el episodio dura varios días.
- **Regla de uso**: las rentabilidades no cruzan sesiones bloqueadas (`splice.sources.instrument_returns` descarta
  el mes); así un cambio de unidad o un contrasplit no registrado no reaparece al día siguiente.

**Cierre**: `docs/calidad/2026-12-02_calidad.md` (informe por fuente con lectura manual). Tests:
`tests/integration/test_quality_checks.py` y `tests/unit/test_splice.py`.
