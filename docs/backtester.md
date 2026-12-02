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

## Dividendos e intereses (decisión del titular)

`BacktestConfig(distributions=..., interest=...)`, por separado, con tres opciones:

| Opción | Qué hace |
|---|---|
| `reinvertir` (por defecto) | El importe neto de retención vuelve a la liquidez invertible y entra en la siguiente compra |
| `liquidez` | Se queda en la cuenta como liquidez apartada: cuenta en el patrimonio, pero no se invierte |
| `retirar` | Sale de la cartera hacia el titular: reduce el patrimonio y aparece como flujo positivo en la TIR |

En las tres **tributa igual** (el IRPF grava el dividendo o el interés aunque no se reinvierta). El día del
cobro el TWR no cambia, pero **después sí**: con `liquidez`, lo apartado no se invierte y lastra la rentabilidad
(caso de la auditoría: 1,64 reinvirtiendo frente a 1,60 apartando, con el precio subiendo un 50 %). Compárense
estrategias siempre con la misma política. (La versión anterior de este documento decía que el TWR no cambiaba:
era falso; auditoría del 2026-12-02.) Con ETFs de
acumulación no hay distribuciones: la elección solo importa con ETFs de distribución, acciones (Fase 6) y la
remuneración de la liquidez.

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
- Retenciones por tipo de instrumento y país (`config/tax.yaml`), **sin verificar**; la deducción por doble
  imposición se limita al 15 % del convenio y el exceso se da por perdido (en la realidad se puede reclamar).

## Revisión independiente (2026-12-02)

Corregido (con test de regresión): **dilución del TWR en cada aportación** (el dinero nuevo participaba del
movimiento del día), **retenciones de acciones extranjeras a 0 %**, vetos espurios por redondeo al alza de
fracciones, splits que inflaban el spread estimado, intereses sobre dividendos recién cobrados, año del rendimiento
(fecha ex), splits en pérdidas pendientes de la regla de los dos meses, cuarentena confundida con deslistado y
acciones corporativas sin filtrar.

Corregido tras la auditoría de la Fase 0 (2026-12-02, con test de regresión cada uno): órdenes pendientes
reescaladas por un split el día de ejecución; la ejecución respeta la liquidez mínima, la reserva del IRPF y la
liquidez apartada (antes solo `cash ≥ 0`); ventas forzosas hasta cubrir la liquidez negativa, revisadas cada
sesión; el peso máximo recorta la orden en vez de vetarla siempre; la reserva del año en curso se calcula con el
año anterior ya liquidado (en una copia); cada decisión sustituye las órdenes pendientes; €STR prevalece sobre
EONIA en su solape; 400 días de precios previos al inicio para el spread estimado. Ver
`docs/calidad/2026-12-02_auditoria.md`.

Dudoso y sin cambiar (interpretación fiscal o efecto pequeño; revisar antes de la Fase 6):
- La regla de los dos meses se evalúa sobre el neto de cada venta, no lote a lote.
- Una misma recompra puede diferir pérdidas de dos ventas distintas (conservador).
- El límite del 25 % de compensación se calcula sobre los saldos antes del arrastre.
- El ITF se suma al coste fiscal de adquisición.
- Los pesos actuales para decidir se calculan con la última versión del precio, no con la vista PIT (no afecta a
  la señal, solo al tamaño de las órdenes).

## Primera ejecución real (2026-12-02, sin optimizar y sin valor de decisión; repetida tras la revisión)

60 % EUNL / 40 % SXRP, 2015-2026, 100 € + 250 €/mes, solo aportaciones:

| Variante | TWR anual | TIR | TIR neta de impuestos | Costes | Operaciones |
|---|---:|---:|---:|---:|---:|
| Sin costes ni impuestos | 7,12 % | 7,72 % | 7,72 % | 0 € | 143 |
| Tarifa fija | 6,25 % | 7,51 % | 6,26 % | 478 € | 143 |
| Tarifa escalonada (sin verificar) | 6,79 % | 7,62 % | 6,36 % | 228 € | 143 |
| Fija, orden mínima de 700 € (≈ trimestral) | 6,68 % | 7,76 % | 6,48 % | 192 € | 47 |

Lectura: con aportaciones pequeñas, la comisión mínima pesa mucho al principio (3 € sobre 100 € es un 3 %). Agrupar
compras reduce los costes a menos de la mitad. Sin ventas no se pagan impuestos durante el periodo; el impuesto
latente al final es de unos 4.300 €. Que la variante trimestral supere a la mensual sin costes es azar del calendario
de compras, no una ventaja: no se debe elegir por este resultado.
