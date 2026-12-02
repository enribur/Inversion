# Plan del hito 0.6: backtester event-driven multiactivo

Estado: **aprobado** (2026-12-02, "Adelante", tras revisar las recomendaciones y buscar sus fallos). Alcance:
`plan_fase0.md` §7. Cierre: **casos sintéticos calculados a mano correctos y test de invariancia (oráculo)**. La
reconciliación con vectorbt es el 0.7; las estrategias de referencia, el 0.8.

## 1. Arquitectura (`src/inversion/backtest/`)

| Módulo | Qué hace |
|---|---|
| `config.py` | Parámetros del backtest (capital, aportaciones, ejecución, tarifa, fiscalidad) y carga de `config/costes.yaml` y `config/tax.yaml` |
| `market.py` | Datos de mercado para **ejecutar y valorar**: precios sin ajustar, distribuciones, splits, FX y €STR, con la última versión conocida. Sesiones bloqueadas por `quality_issue` excluidas |
| `costs.py` | Comisión (tarifa fija o escalonada de IBKR, con mínimo por orden), medio spread, slippage, cambio de divisa e ITF |
| `ledger.py` | Contabilidad en EUR: liquidez por divisa, lotes FIFO, splits, distribuciones y su retención |
| `tax.py` | IRPF del ahorro: escala por año, regla de los dos meses, compensación (25 % cruzado, 4 años), pago en junio del año siguiente |
| `orders.py` | De pesos objetivo a órdenes: solo con aportaciones (por defecto) o rebalanceo completo con banda; tamaño mínimo de orden; títulos enteros |
| `risk.py` | Risk Engine básico con veto: liquidez mínima, peso máximo por instrumento, sin saldo negativo |
| `engine.py` | Bucle diario: aportaciones → decisión con vista PIT → veto → ejecución en la sesión siguiente → valoración |
| `results.py` | NAV por participaciones (TWR), TIR por flujos (MWR), métricas, impuesto latente y registro en MLflow |

**Separación clave**: la estrategia **decide** solo con una `PitView` de la fecha de decisión (`as_of` = día `t` a las
23:00 UTC). La **ejecución y la valoración** usan el mejor dato disponible del precio que de verdad hubo (última
versión), porque ese precio no es una información que se use para decidir.

## 2. Decisiones (revisadas)

| # | Decisión | Elegido |
|---|---|---|
| 1 | Precio de ejecución | **Subasta de cierre de la sesión siguiente** a la decisión; la apertura queda como prueba de sensibilidad |
| 2 | Spread | Suelo por tramo de volumen negociado (mediana de 60 sesiones conocidas en `t`) × (volatilidad de 20 sesiones / de 250), acotado entre 1 y 4. Slippage de 2 pb. Parámetros fijos en `config/costes.yaml` |
| 3 | Deslistado | Sin precio durante 30 días naturales con posición abierta → baja al último cierre válido (ETF: liquidación, **venta con tributación**; acción: menos el descuento de `config/deslistados.yaml`, por defecto 30 %, con clasificación manual en la Fase 6). Nunca se usa la marca "deslistado" de hoy |
| 4 | ITF | Listas 2021-2026 (2021 y 2022 recuperadas de la Wayback Machine); nada antes del 16-01-2021 |
| 5 | Fiscalidad | IRPF individual; escala del ahorro por año en `config/tax.yaml` (**pendiente de verificar con el BOE por el titular**); otros ingresos del ahorro como parámetro (0 por defecto). Antes de 2015 se aplican las reglas de 2015, marcadas como supuesto |
| 6 | Tarifa | Fija (0,05 %, mínimo 3 €) y escalonada (mínimo pendiente de verificar), las dos simuladas; la de hoy para todo el histórico |
| 7 | Capital | **Caso base: 100 € iniciales y 250 €/mes**; rebalanceo solo con aportaciones; tamaño mínimo de orden; fracciones solo como opción manual (IBKR no las admite por API) |
| — | Dividendos e intereses | **Elección del titular** (2026-12-02): reinvertir (por defecto), dejar en liquidez o retirar, por separado; tributan igual |
| — | Liquidez | IBKR no remunera los primeros 10.000 € de una cuenta pequeña: interés 0 en el caso base (parámetro) |

## 3. Casos calculados a mano (`tests/unit/test_backtest_cases.py`)

1. Compra y venta de un ETF en EUR: comisión mínima, spread y plusvalía.
2. FIFO con tres compras y una venta parcial.
3. Regla de los dos meses: pérdida diferida por recompra y liberada al vender lo recomprado.
4. Distribución con retención en origen y tributación en el año.
5. Compra en USD: tipo del BCE, coste de cambio y plusvalía en EUR que incluye la divisa.
6. Split 1:10 con posición abierta, sin plusvalía; contrasplit.
7. Acción española de la lista del ITF (0,2 %) frente a otra fuera de la lista.
8. Compensación entre años y límite del 25 % entre rendimientos y ganancias.
9. Deslistado con posición abierta: liquidación con tributación.
10. Aportación por debajo del tamaño mínimo: se acumula hasta llegar a él.
11. Pago del impuesto en junio del año siguiente con liquidez insuficiente: venta forzosa registrada.
12. Orden vetada por el Risk Engine (liquidez mínima).

Más el **test de invariancia**: cambiar o envenenar los datos posteriores a `T` no cambia nada hasta `T`. Una
estrategia con una puerta trasera al futuro tiene que fallarlo (prueba de que el test detecta fugas).

## 4. Fuera del 0.6

Fondos y traspasos; cripto (Fase 7); optimizador (Fase 1); participación en el volumen como límite duro (solo aviso:
el volumen de EODHD no recoge la negociación fuera de bolsa).
