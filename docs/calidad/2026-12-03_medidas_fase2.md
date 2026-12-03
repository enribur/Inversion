# Medidas de la Fase 2: acciones enteras y caída real — 2026-12-03

Datos `as_of=2026-12-03T13:02:06.416409+00:00`; sistema congelado con la regla v4; tarifa fija de IBKR, umbral de 500 € y aportaciones de la validación del 1.4. Tiempo: 0.1 min.

## 1. Acciones enteras frente a fracciones

| Ventana | Modo | TWR anual | Caída máx. | Neto tras IRPF | Desviación en régimen media / p95 / máx | RV mínima en régimen | Desviación media 1.os 24 meses | Meses hasta desviación ≤ 5 % | Efectivo medio | Operaciones | Costes |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 2010-2026 (4GLD) | fracciones | 5.01 % | -12.6 % | 73.908 € | 4.2 % / 7.1 % / 10.8 % | 23.6 % | 21.7 % | 29 | 3.1 % | 120 | 479 € |
| 2010-2026 (4GLD) | enteras | 5.06 % | -13.1 % | 73.436 € | 3.5 % / 5.7 % / 7.2 % | 24.6 % | 18.8 % | 16 | 2.8 % | 135 | 510 € |
| 2020-2026 (8PSG) | fracciones | 5.42 % | -8.1 % | 24.416 € | 6.0 % / 9.3 % / 10.8 % | 22.7 % | 20.2 % | 33 | 5.6 % | 46 | 174 € |
| 2020-2026 (8PSG) | enteras | 5.41 % | -9.0 % | 24.142 € | 3.4 % / 6.1 % / 7.0 % | 27.7 % | 18.4 % | 17 | 6.0 % | 47 | 171 € |

Desviación = ½ Σ |peso real − objetivo| a fin de mes: la fracción de la cartera que está donde no toca. Régimen = desde el mes 25 (el arranque con 100 € y compras de 500 € se muestra aparte).

## 2. Caída real frente a la de referencia en cada decisión mensual

| Caso | |real − referencia| media / p95 / máx | Meses | Meses con otro escalón requerido |
|---|---|---|---|
| sistema (regla 25 %) | 0,33 % / 1,15 % / 2,22 % | 193 | 0 |
| control (límite 17 %) | 0,43 % / 1,90 % / 2,22 % | 193 | 7 |

## Errata (2026-12-03, revisión crítica)

- Las cifras no cambian.
- **Desviación:** se medía siempre frente al escalón 0. Es correcto aquí porque la regla no cambió de escalón en
  ninguna de las dos ventanas, pero el script ya la mide frente al escalón vigente.
- **Explicación retirada:** que las acciones enteras sigan mejor la mezcla no tiene un mecanismo demostrado. Ver
  docs/plan_fase2.md §5.

