# Reconciliación del backtester con vectorbt (hito 0.7, 2026-12-02)

`tests/reconciliation/test_vectorbt.py`. Misma estrategia y datos en los dos motores: rebalanceo mensual a pesos
fijos, decisión con el cierre de la primera sesión del mes, ejecución al cierre de la sesión siguiente, fracciones,
sin costes ni impuestos. Criterio (`plan_fase0.md`): diferencia de CAGR < 0,1 pp/año.

| Caso | CAGR nuestro | CAGR vectorbt | Diferencia | Patrimonio final (nuestro / vectorbt) |
|---|---:|---:|---:|---:|
| Sintético, 3 instrumentos 50/30/20, 2018-2024 | 9,534 % | 9,591 % | −0,057 pp | 18.913 / 18.982 |
| Real, EUNL/SXRP 60/40, 2015-2026 | 7,240 % | 7,318 % | −0,078 pp | 22.990 / 23.190 |

**Ambos dentro del criterio.** La diferencia es sistemática (siempre por debajo), así que se ha buscado su causa en
vez de darla por buena:

- **Contabilidad**: dando a vectorbt **nuestras mismas operaciones** (títulos y precio de ejecución), los dos
  patrimonios coinciden sesión a sesión con una diferencia relativa < 1e-9. La contabilidad (liquidez, posiciones,
  valoración) es idéntica.
- **Causa de la diferencia**: la política de órdenes. Nuestro motor fija los títulos con el precio **conocido al
  decidir** (cierre de `t`) y ejecuta en `t+1`; si el precio cambia, queda algo de liquidez sin invertir o falta
  para completar el peso. vectorbt, con `targetpercent`, ajusta exactamente al peso objetivo con el precio de
  ejecución, que en la realidad no se conoce al enviar la orden. Nuestra convención es la realista; la pequeña
  pérdida (≈ 0,06-0,08 pp/año) es el coste de no conocer el precio de ejecución.

**Funciones que vectorbt no tiene** (no se comparan; se validan con los casos calculados a mano del 0.6): comisión
mínima por orden, títulos enteros, IRPF (FIFO, dos meses, compensación), ITF, retenciones, deslistado y
aportaciones con unitización.
