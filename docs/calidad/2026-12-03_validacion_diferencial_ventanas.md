# Validación diferencial con 75 ventanas de 10 años — 2026-12-03

Generado por `scripts/validacion_diferencial_ventanas.py` (familia `validacion_motor`), preregistrado en `docs/plan_hito_1_4.md` §6.2 bis antes de ejecutarlo. Mezcla moderada con límites, fracciones, 100 € + 250 €/mes; ventanas de 120 meses que empiezan cada mes de 2010-10-01 a 2016-12-01 (muy solapadas, no independientes). Δ = patrimonio final frente a la variante actual en la misma ventana. Datos por ventana: `2026-12-03_validacion_diferencial_ventanas.csv`.

**Mayor error diferencial** (variantes que cumplen la tolerancia absoluta): +0,27 %. **Umbral de adopción:** **0,53 %** del patrimonio.

| Variante | Media Δ motor | Media Δ simulador | Error | P10-P90 motor | P10-P90 simulador | Ventanas con Δ > 0 (motor / sim.) | Correlación | Mediana abs. dif. CAGR (pp) | Mediana abs. dif. caída (pp) | Tolerancia 1.2 |
|---|---|---|---|---|---|---|---|---|---|---|
| actual | — | — | — | — | — | — | — | 0.085 | 0.08 | pasa |
| umbral_500 | +0,33 % | +0,60 % | 0,27 % | -0,24 % a +0,93 % | -0,14 % a +1,38 % | 73% / 85% | 0.29 | 0.122 | 0.13 | pasa |
| umbral_1000 | -0,11 % | +0,16 % | 0,26 % | -0,94 % a +0,85 % | -0,60 % a +0,99 % | 44% / 57% | 0.35 | 0.173 | 0.17 | pasa |
| monetario | +0,06 % | +0,14 % | 0,08 % | -0,78 % a +1,09 % | -0,67 % a +1,05 % | 47% / 51% | 0.90 | 0.194 | 0.17 | pasa |
| escalonada | +0,70 % | +0,75 % | 0,05 % | +0,51 % a +0,82 % | +0,71 % a +0,80 % | 100% / 100% | 0.05 | 0.069 | 0.05 | pasa |
| escalonada_umbral_500 | +0,63 % | +0,87 % | 0,25 % | +0,07 % a +1,21 % | +0,19 % a +1,68 % | 92% / 97% | 0.26 | 0.111 | 0.12 | pasa |

## Notas

1. **Pasa.** Con 75 ventanas, el mayor error diferencial baja del 2,53 % (una sola historia) al 0,27 %, y el umbral de adopción queda en el **0,53 %** del patrimonio, por debajo del 2 % de parada. Todas las variantes cumplen la tolerancia absoluta del 1.2 (mediana de la diferencia de CAGR entre 0,07 y 0,19 pp). Se ejecutó una sola vez, con la regla subida antes (commit 43fcf0f y corrección a 75 ventanas antes de ejecutar).
2. **Tarifa escalonada:** +0,70 % en el motor y +0,75 % en el simulador (error 0,05 %), en todas las ventanas. Supera el umbral en los dos lados. La correlación entre ventanas es baja porque el efecto casi no varía de una ventana a otra (es un ahorro fijo por orden), no porque los lados discrepen.
3. **Umbral de compra:** el efecto medio es pequeño y del orden del error (500 €: +0,33 % en el motor y +0,60 % en el simulador; 1.000 €: −0,11 % y +0,16 %). El simulador lo sobrestima unos 0,27 pp, de forma sistemática. Ninguno llega al umbral en el motor.
4. **Monetario:** +0,06 % en el motor y +0,14 % en el simulador, con una correlación de 0,90. Es pequeño porque las ventanas de 2010 a 2016 pasan casi todas por los años de tipos negativos, cuando XEON perdía y el efectivo en IBKR rendía un 0 %. Con los tipos de hoy (€STR ≈ 2 %), el efecto esperado es mayor. Eso lo medirán los ensayos con las rentabilidades declaradas.
5. **Siguiente paso** (plan, §7): preregistrar los ensayos operativos con este umbral (0,53 %) y ejecutarlos con las trayectorias del hito 1.3.
