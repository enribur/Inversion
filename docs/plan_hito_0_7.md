# Plan del hito 0.7: reconciliación con vectorbt

Estado: **hecho** (2026-12-02), dentro de la autorización del titular para continuar la Fase 0. Criterio de
`plan_fase0.md`: **diferencia de CAGR < 0,1 pp/año en la misma estrategia sin costes**, y diferencias explicadas.

## Qué se compara

vectorbt es un motor vectorizado independiente: si nuestro backtester y vectorbt coinciden con la misma estrategia
y los mismos datos, un error de contabilidad tendría que estar en los dos a la vez.

| Caso | Datos | Estrategia | Criterio |
|---|---|---|---|
| A. Sintético | Mercado sintético de 3 instrumentos (el del test de invariancia) | Pesos fijos 50/30/20, rebalanceo mensual, sin costes ni impuestos, capital inicial sin aportaciones, fracciones permitidas | CAGR con diferencia < 0,1 pp/año; patrimonio final < 0,5 % |
| B. Real | EUNL.XETRA y SXRP.XETRA, 2015-2026 | 60/40 mensual, mismas condiciones | Igual |
| C. Real con costes | Ídem, con comisión proporcional y spread fijos | Igual en los dos motores | Diferencia explicada partida a partida |

Para que la comparación sea justa, las dos implementaciones tienen que usar la misma convención: decisión con el
cierre de `t` y ejecución al cierre de `t+1`, fracciones, sin comisión mínima (vectorbt no la modela igual). Las
diferencias que queden (comisión mínima, títulos enteros, impuestos) son funciones que vectorbt no tiene: se
documentan, no se "corrigen" para cuadrar.

## Dependencia

`vectorbt` solo como dependencia de desarrollo (grupo `dev`): sirve para verificar, no entra en el sistema.
Si su instalación en Python 3.12/arm64 da problemas, la alternativa es un motor vectorizado mínimo escrito aparte
con pandas (cálculo de pesos y rentabilidades a mano), con el mismo criterio.

## Entregables

- `tests/reconciliation/test_vectorbt.py` (casos A y B; B se salta sin base de datos).
- `docs/calidad/<fecha>_reconciliacion.md` con la tabla de diferencias y su explicación.

## Resultado

Casos A y B dentro del criterio (−0,057 y −0,078 pp/año); diferencia explicada por la política de órdenes, con la
contabilidad idéntica a vectorbt cuando se le dan las mismas operaciones. El caso C (con costes) no se hace: vectorbt
no modela la comisión mínima, que es el coste dominante con el capital del titular; los costes se validan con los
casos calculados a mano. Informe: `docs/calidad/2026-12-02_reconciliacion.md`.
