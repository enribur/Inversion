# Backtester (hito 0.6)

Código en `src/inversion/backtest/`; plan y decisiones en `docs/plan_hito_0_6.md`.

## Cómo se usa

```python
from inversion.backtest.config import BacktestConfig, load_costs, load_tax, load_delisting
from inversion.backtest.data import load_market, symbol_ids
from inversion.backtest.engine import FixedWeights, run_backtest
from inversion.backtest.results import metrics, log_to_mlflow
from inversion.db.schema import metadata
from inversion.pit.api import SqlPitReader

ids = symbol_ids(engine, ["EUNL.XETRA", "SXRP.XETRA"])
market = load_market(engine, list(ids.values()), start, end)
cfg = BacktestConfig(start=start, end=end)  # caso base: 100 € + 250 €/mes, solo aportaciones
res = run_backtest(cfg, FixedWeights({...}), market, SqlPitReader(engine, metadata),
                   load_costs(), load_tax(), load_delisting())
metrics(res, market)
```

Cada ejecución que se use para decidir algo se registra con `log_to_mlflow`: cuenta como un intento para el
Deflated Sharpe.

## Qué protege de los sesgos

| Riesgo | Protección | Test |
|---|---|---|
| Lookahead en la decisión | La estrategia solo recibe una `PitView` (23:00 UTC del día) | `tests/lookahead/test_backtest_invariance.py` |
| Lookahead en la ejecución | Orden decidida en `t`, ejecutada en la sesión siguiente; el spread usa solo sesiones anteriores | ídem |
| El propio test no detecta fugas | Estrategia de control con puerta trasera al futuro: tiene que incumplirlo | ídem |
| Supervivencia | Deslistado deducido de 30 días sin filas de precio, nunca de la marca de hoy | caso 9 |
| Datos malos | Las sesiones con incidencias de bloqueo (hito 0.5) no se usan para ejecutar ni valorar | cargador |
| Costes subestimados | Comisión mínima por orden, spread que se ensancha con la volatilidad, ×2 como prueba de estrés | casos 1, 5, 7 |
| Aportaciones confundidas con rentabilidad | TWR por participaciones y TIR por flujos | `test_backtest_results.py` |

## Supuestos declarados (afectan a los resultados)

- La tarifa de hoy se aplica a todo el histórico; la escalonada y el cambio de divisa están **sin verificar**.
- Escala del IRPF **pendiente de verificar con el BOE por el titular**; antes de 2015 se aplican las reglas de 2015.
- Valores homogéneos = mismo instrumento (no se agrupan cotizaciones del mismo ISIN en varias bolsas).
- Las distribuciones en otra divisa se convierten sin coste (en la cuenta real quedarían en esa divisa).
- La ejecución y la valoración usan la última versión del precio (el precio que de verdad hubo).
- Interés de la liquidez 0 por debajo de 10.000 € (IBKR), sin verificar.
- Fracciones de participación: solo opción manual (IBKR no las admite por API).

## Primera ejecución real (2026-12-02, sin optimizar y sin valor de decisión)

60 % EUNL / 40 % SXRP, 2015-2026, 100 € + 250 €/mes, solo aportaciones:

| Variante | TWR anual | TIR | TIR neta de impuestos | Costes | Operaciones |
|---|---:|---:|---:|---:|---:|
| Sin costes ni impuestos | 7,11 % | 7,72 % | 7,72 % | 0 € | 143 |
| Tarifa fija | 6,24 % | 7,51 % | 6,26 % | 478 € | 143 |
| Tarifa escalonada (sin verificar) | 6,78 % | 7,62 % | 6,36 % | 228 € | 143 |
| Fija, orden mínima de 700 € (≈ trimestral) | 6,65 % | 7,76 % | 6,48 % | 192 € | 47 |

Lectura: con aportaciones pequeñas, la comisión mínima pesa mucho al principio (3 € sobre 100 € es un 3 %). Agrupar
compras reduce los costes a menos de la mitad. Sin ventas no se pagan impuestos durante el periodo; el impuesto
latente al final es de unos 4.300 €. Que la variante trimestral supere a la mensual sin costes es azar del calendario
de compras, no una ventaja: no se debe elegir por este resultado.
