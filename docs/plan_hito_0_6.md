# Plan del hito 0.6: backtester event-driven multiactivo

Estado: **propuesto, pendiente de aprobación** (2026-12-02). Alcance: `plan_fase0.md` §7. Cierre: **10 casos
sintéticos calculados a mano correctos y test de la señal oráculo**. La reconciliación con vectorbt es el 0.7.

## 1. Arquitectura (`src/inversion/backtest/`)

| Módulo | Qué hace |
|---|---|
| `clock.py` | Reloj diario: sesiones por bolsa (días con precio en los datos más el calendario de festivos), fin de mes |
| `data.py` | Vista del mercado en la fecha `t` **solo a través del lector PIT** (`as_of` = cierre de `t` + 3 h): precios, distribuciones, splits, FX, €STR, ITF e incidencias de bloqueo |
| `orders.py` | Órdenes objetivo (pesos) → órdenes en títulos, enteros, con mínimo de operación y límite de participación en el volumen |
| `execution.py` | Ejecución en la apertura de `t+1` (configurable: cierre de `t+1`), con spread, slippage, impacto y comisión |
| `costs.py` | Tarifa de IBKR por bolsa (`config/costes.yaml`), FX de IBKR, ITF (0,2 % en compras de españolas de la lista del año) |
| `ledger.py` | Contabilidad en EUR: liquidez por divisa, lotes FIFO por instrumento, distribuciones netas de retención, splits |
| `tax.py` | IRPF del ahorro por año (`config/tax.yaml`): FIFO, regla de los dos meses, compensación de pérdidas (4 años, 25 % cruzado entre rendimientos y ganancias), retenciones en origen y deducción por doble imposición |
| `engine.py` | Bucle: datos de `t` → estrategia → Risk Engine (veto; en el 0.6 solo límites básicos) → órdenes → ejecución en `t+1` |
| `results.py` | NAV bruto, neto de costes y neto de impuestos; operaciones; costes e impuestos desglosados; métricas; MLflow |

**Reglas que protegen de sesgos**:
- La estrategia solo recibe la vista PIT de `t`. Test oráculo: una estrategia que "ve" la rentabilidad de `t+1`
  tiene que fallar el test de no-lookahead (el motor no se la puede dar), y una que la recibe por la puerta de atrás
  debe dar resultados imposibles, lo que prueba que el test detecta la fuga.
- Un instrumento no se puede comprar antes de su primer precio válido, ni con una sesión bloqueada (`quality_issue`).
- Liquidez mínima configurable siempre; el Risk Engine puede vetar cualquier orden.

## 2. Decisiones que necesito del titular

| # | Decisión | Recomendación |
|---|---|---|
| 1 | **Precio de ejecución** | Apertura de `t+1` con la mitad del spread estimado, más 5 pb de slippage. El cierre de `t` sería lookahead |
| 2 | **Spread estimado** por instrumento (EODHD no da bid/ask) | Tabla por tipo y volumen medio: 5 pb los ETFs grandes, 15 pb los medianos, 40 pb los poco negociados; ×2 en la prueba de estrés |
| 3 | **Deslistado** (EODHD no da el valor final) | Venta forzosa al último cierre válido **con un descuento del 30 %** para acciones, y sin descuento para ETFs (se liquidan al valor liquidativo). Conservador; la Fase 6 lo afinará |
| 4 | **ITF de 2021 y 2022** (listas no disponibles) | Usar la de 2023 para 2021-2022, marcada como supuesto. Alternativa: no hacer backtests de acciones españolas antes de 2023 |
| 5 | **Fiscalidad**: tramos del ahorro por año desde 2015 en `config/tax.yaml` | Los tomo del BOE y los verificas tú antes de usarlos. ¿Tributación individual, sin otras ganancias en el año? (afecta al tramo) |
| 6 | **Tarifa de IBKR**: fija o escalonada | Fija (*Fixed*) por bolsa, de la web de IBKR con fecha de consulta; las tarifas pasadas no están publicadas, así que la actual se aplica a todo el histórico (supuesto declarado) |
| 7 | **Aportaciones periódicas** | Parámetro (0 por defecto); con aportaciones, el rebalanceo las usa antes que vender |

## 3. Los 10 casos sintéticos (calculados a mano en el test)

1. Compra y venta de un ETF en EUR: comisión, spread y plusvalía.
2. FIFO con tres compras y una venta parcial.
3. Regla de los dos meses: pérdida diferida por recompra en 2 meses y liberada al vender los recomprados.
4. Distribución de un ETF irlandés con retención y su reinversión.
5. Compra en USD: FX del BCE más coste de cambio; ganancia por divisa incluida en la plusvalía en EUR.
6. Split 1:10 con posición abierta: títulos y coste por título ajustados, sin plusvalía.
7. Compra de acción española de la lista del ITF (0,2 %) y otra fuera de la lista (0 %).
8. Compensación de pérdidas entre años y límite del 25 % entre rendimientos y ganancias.
9. Deslistado con posición abierta (regla de la decisión 3).
10. Orden que supera el límite de participación en el volumen: ejecución parcial y resto al día siguiente.

Más: liquidez remunerada al €STR menos un diferencial, liquidez mínima respetada y orden vetada por el Risk Engine.

## 4. Fuera del 0.6

Fondos y traspasos (prioridad baja por la decisión del 2026-12-01: solo ETFs/ETCs/ETPs en IBKR), cripto (Fase 7),
optimizador de cartera (Fase 1). Las estrategias de referencia se preregistran y ejecutan en el 0.8.
