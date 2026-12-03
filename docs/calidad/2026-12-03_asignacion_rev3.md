# Asignación estratégica de los tres perfiles (hito 1.3) — 2026-12-02

Generado por `scripts/asignacion_fase1.py` con el preregistro `config/preregistro_fase1.yaml` (commit b182d50a5c), datos conocidos el 2026-12-02T21:06:38+00:00. Familia `fase1_asignacion`: 304 configuraciones registradas. 303 evaluaciones reutilizadas.

**Todo lo de este informe es una PREDICCIÓN** condicionada a las rentabilidades declaradas (€STR 2,44 %, bono a 5 años 3,46 %, primas de la renta variable del 2 %, 3,5 % y 5 %), salvo las caídas en las crisis, que usan rentabilidades históricas con tu política.

**Revisión 3** (aprobada el 2026-12-03, preregistro versión 2, commit b182d50a5c): si en un perfil ninguna mezcla supera el escenario sintético, se elige la que menos pierde en él entre las que cumplen las crisis reales, la probabilidad, la segunda semilla y las mitades. Reutiliza los 303 ensayos de la versión 1 (commit daa3430ec5, datos del 2026-12-02T21:06:38+00:00); el informe original es `docs/calidad/2026-12-02_asignacion.md`.

## 1. Resultado

| Perfil | Límite | Elegida por la regla | Adoptada | Qué la limita |
|---|---|---|---|---|
| prudente | −15 % | rv15_bon50_oro10_liq25 (renta variable 15 %, bonos 50 %, oro 10 %, liquidez 25 %) | rv15_bon50_oro10_liq25 (renta variable 15 %, bonos 50 %, oro 10 %, liquidez 25 %) | regla de reserva: la que menos pierde en el sintético (-19,3 % frente a −15 %) |
| moderado | −25 % | rv30_bon35_oro15_liq20 (renta variable 30 %, bonos 35 %, oro 15 %, liquidez 20 %) | rv30_bon35_oro15_liq20 (renta variable 30 %, bonos 35 %, oro 15 %, liquidez 20 %) | regla de reserva: la que menos pierde en el sintético (-27,0 % frente a −25 %) |
| dinamico | −35 % | rv45_bon30_oro10_liq15 (renta variable 45 %, bonos 30 %, oro 10 %, liquidez 15 %) | rv45_bon30_oro10_liq15 (renta variable 45 %, bonos 30 %, oro 10 %, liquidez 15 %) | crisis sintético (RV −55 %, bonos −15 % en 18 meses) (-34.7 % frente a −35 %) |

## 2. Perfil prudente

**Elección a cada prima:** 2,0 %: rv15_bon45_oro15_liq25; 3,5 %: rv15_bon45_oro15_liq25; 5,0 %: rv15_bon45_oro15_liq25.
**Estable entre primas:** sí. **Segunda semilla:** rv15_bon45_oro15_liq25.
**Mitades:** A: rv15_bon50_oro10_liq25 (comprobación cruzada pasa); B: rv15_bon45_oro15_liq25 (comprobación cruzada falla).
- ninguna mezcla supera el sintético: regla de reserva (revisión 3), la que menos pierde en él entre las que cumplen las crisis reales y la probabilidad
- mitades: falla una comprobación cruzada; se toma la más prudente (rv15_bon50_oro10_liq25)
- Frente a las alternativas: ninguna alternativa cumple las crisis reales y la probabilidad: se adopta la elegida.

| Medida | Valor |
|---|---|
| Probabilidad de superar el límite (peor caso, prima central) | 2,2 % |
| · completa, bloques 12-24 | 2,2 % |
| · completa, bloques 36 | 1,0 % |
| · desde_1999, bloques 12-24 | 0,4 % |
| · desde_1999, bloques 36 | 0,1 % |
| Crisis 1973-74 (caída diaria) | -8,0 % |
| Crisis 1973-74 (oro = liquidez) (caída diaria) | -8,7 % |
| Crisis 2000-03 (caída diaria) | -4,7 % |
| Crisis 2007-09 (caída diaria) | -5,8 % |
| Crisis 2022 (caída diaria) | -7,6 % |
| Crisis sintético (RV −55 %, bonos −15 % en 18 meses) (caída diaria) | -19,3 % |
| Caída mediana en 10 años | -8,4 % |
| Patrimonio a 10 años p5 / p50 / p95 (aportado 29.850 €) | 30.322 € / 34.578 € / 39.849 € |
| Patrimonio p50 real (inflación 2 %) | 28.366 € |
| Patrimonio p50 tras IRPF latente, por prima | 33.375 € / 33.710 € / 34.052 € |
| Sensibilidad España 0 %: probabilidad / peor crisis | 2,2 % / -19,3 % |
| Sensibilidad España 15 %: probabilidad / peor crisis | 2,3 % / -19,4 % |
| Sensibilidad con comisión mínima | 7,6 % |
| Sensibilidad sin sintético | rv15_bon60_oro10_liq15 |
| Sensibilidad P con margen fijo 1.2 | 6,0 % |
| Sensibilidad P con caída mensual sin margen | 1,3 % |
| Sensibilidad fondo multiactivo: patrimonio neto p50 | 33.676 € |

## 2. Perfil moderado

**Elección a cada prima:** 2,0 %: rv30_bon30_oro15_liq25; 3,5 %: rv30_bon30_oro15_liq25; 5,0 %: rv30_bon30_oro15_liq25.
**Estable entre primas:** sí. **Segunda semilla:** rv30_bon30_oro15_liq25.
**Mitades:** A: rv30_bon35_oro15_liq20 (comprobación cruzada pasa); B: rv30_bon30_oro15_liq25 (comprobación cruzada falla).
- ninguna mezcla supera el sintético: regla de reserva (revisión 3), la que menos pierde en él entre las que cumplen las crisis reales y la probabilidad
- mitades: falla una comprobación cruzada; se toma la más prudente (rv30_bon35_oro15_liq20)
- Frente a las alternativas: ninguna alternativa cumple las crisis reales y la probabilidad: se adopta la elegida.

| Medida | Valor |
|---|---|
| Probabilidad de superar el límite (peor caso, prima central) | 2,2 % |
| · completa, bloques 12-24 | 2,2 % |
| · completa, bloques 36 | 1,4 % |
| · desde_1999, bloques 12-24 | 1,2 % |
| · desde_1999, bloques 36 | 0,9 % |
| Crisis 1973-74 (caída diaria) | -12,6 % |
| Crisis 1973-74 (oro = liquidez) (caída diaria) | -18,4 % |
| Crisis 2000-03 (caída diaria) | -14,9 % |
| Crisis 2007-09 (caída diaria) | -13,8 % |
| Crisis 2022 (caída diaria) | -7,8 % |
| Crisis sintético (RV −55 %, bonos −15 % en 18 meses) (caída diaria) | -27,0 % |
| Caída mediana en 10 años | -13,9 % |
| Patrimonio a 10 años p5 / p50 / p95 (aportado 29.850 €) | 29.283 € / 35.690 € / 43.589 € |
| Patrimonio p50 real (inflación 2 %) | 29.278 € |
| Patrimonio p50 tras IRPF latente, por prima | 33.948 € / 34.626 € / 35.335 € |
| Sensibilidad España 0 %: probabilidad / peor crisis | 2,3 % / -27,1 % |
| Sensibilidad España 15 %: probabilidad / peor crisis | 2,2 % / -27,1 % |
| Sensibilidad con comisión mínima | 4,7 % |
| Sensibilidad sin sintético | rv35_bon55_oro5_liq5 |
| Sensibilidad P con margen fijo 1.2 | 6,6 % |
| Sensibilidad P con caída mensual sin margen | 1,4 % |
| Sensibilidad fondo multiactivo: patrimonio neto p50 | 34.690 € |

## 2. Perfil dinamico

**Elección a cada prima:** 2,0 %: rv45_bon30_oro10_liq15; 3,5 %: rv45_bon30_oro10_liq15; 5,0 %: rv45_bon30_oro10_liq15.
**Estable entre primas:** sí. **Segunda semilla:** rv45_bon30_oro10_liq15.
**Mitades:** A: rv45_bon30_oro10_liq15 (comprobación cruzada pasa); B: rv45_bon30_oro10_liq15 (comprobación cruzada pasa).
- Frente a las alternativas: ninguna alternativa cumple el límite: se adopta la elegida.

| Medida | Valor |
|---|---|
| Probabilidad de superar el límite (peor caso, prima central) | 2,9 % |
| · completa, bloques 12-24 | 2,8 % |
| · completa, bloques 36 | 2,1 % |
| · desde_1999, bloques 12-24 | 2,8 % |
| · desde_1999, bloques 36 | 2,9 % |
| Crisis 1973-74 (caída diaria) | -23,4 % |
| Crisis 1973-74 (oro = liquidez) (caída diaria) | -28,3 % |
| Crisis 2000-03 (caída diaria) | -24,6 % |
| Crisis 2007-09 (caída diaria) | -21,7 % |
| Crisis 2022 (caída diaria) | -9,6 % |
| Crisis sintético (RV −55 %, bonos −15 % en 18 meses) (caída diaria) | -34,7 % |
| Caída mediana en 10 años | -19,7 % |
| Patrimonio a 10 años p5 / p50 / p95 (aportado 29.850 €) | 28.241 € / 37.235 € / 48.433 € |
| Patrimonio p50 real (inflación 2 %) | 30.546 € |
| Patrimonio p50 tras IRPF latente, por prima | 34.862 € / 35.879 € / 36.923 € |
| Sensibilidad España 0 %: probabilidad / peor crisis | 3,1 % / -34,8 % |
| Sensibilidad España 15 %: probabilidad / peor crisis | 2,8 % / -34,7 % |
| Sensibilidad con comisión mínima | 4,3 % |
| Sensibilidad sin sintético | rv50_bon40_oro5_liq5 |
| Sensibilidad P con margen fijo 1.2 | 8,3 % |
| Sensibilidad P con caída mensual sin margen | 1,8 % |
| Sensibilidad fondo multiactivo: patrimonio neto p50 | 35.814 € |

## 3. Alternativas de control (prima central)

| Perfil | Alternativa | Probabilidad (peor caso) | Peor crisis | Patrimonio neto p50 | ¿Cumple? |
|---|---|---|---|---|---|
| dinamico | 50/35/10/5 | 4,9 % | -37,7 % | 36.654 € | no |
| dinamico | perfil dinámico 60/25/10/5 | 18,8 % | -41,7 % | 37.130 € | no |
| moderado | 40/55/0/5 | 10,7 % | -34,9 % | 36.125 € | no |
| moderado | 50/35/10/5 | 34,6 % | -36,5 % | 36.531 € | no |
| moderado | perfil moderado 40/40/10/10 | 9,5 % | -33,2 % | 35.878 € | no |
| prudente | informativa: cartera permanente | 49,9 % | -22,0 % | 34.041 € | no |
| prudente | paridad de riesgo | 7,4 % | -22,0 % | 34.506 € | no |
| prudente | perfil prudente 25/50/10/15 | 13,8 % | -25,8 % | 34.770 € | no |

## 4. Registro y sobreajuste (informan, no deciden)

Serie histórica real de cada (mezcla, perfil) de la rejilla, en exceso de liquidez. Mejor Sharpe: rv25_bon60_oro10_liq5@prudente (0.146 mensual). N bruto 295, N efectivo 11. PSR 1.000; Deflated Sharpe con N bruto 0.994 y con N efectivo 0.999; PBO 0.28.

Con rentabilidades declaradas, la elección no busca el mejor Sharpe histórico sino el riesgo que cabe; estas cifras miden cuánto podría engañar la historia si se eligiera por ella.

## 5. Notas

1. **Origen del informe.** Lo genera `scripts/asignacion_fase1_rev3.py`, que reutiliza la plantilla de `scripts/asignacion_fase1.py`; por eso la cabecera nombra ese script. Los 303 ensayos se reconstruyen desde MLflow, con un test de ida y vuelta exacta. El Deflated Sharpe y la PBO son idénticos a los del informe original, lo que confirma que las series se reproducen. La revisión quedó registrada como el ensayo 304.
2. **Las mezclas adoptadas no son las que perdían menos en el sintético.** Esas eran 15/45/15/25 y 30/30/15/25. Las eligió la regla en las tres primas y con las dos semillas, pero fallaron la comprobación cruzada de las mitades: en 1980-2002 superan el 5 % de probabilidad. Es la época de los grandes descensos del oro, y las dos llevan el oro en el 15 %. La regla preregistrada toma entonces la más prudente: 15/50/10/25 y 30/35/15/20, que pierden 0,5-0,6 puntos más en el sintético. **La comprobación fuera de muestra hizo su trabajo:** impidió depender del oro máximo.
3. **El límite de cada perfil no se cumple en el sintético:** prudente −19,3 % (límite −15 %), moderado −27,0 % (límite −25 %). En las crisis reales quedan muy por dentro: el peor caso es −8,7 % en el prudente y −18,4 % en el moderado, los dos en 1973-74 con el oro rindiendo como la liquidez. El titular aceptó esta condición al aprobar la revisión 3.
4. **Prudente: la comisión mínima es un riesgo abierto.** Con la comisión mínima de 3 € también en el riesgo, su probabilidad sube al 7,6 % y no cumpliría. El moderado (4,7 %) y el dinámico (4,3 %) quedan cerca del 5 %. El hito 1.4 (frecuencia de compra, fondos frente a ETFs) debe resolverlo antes de adoptar el prudente.
5. **El oro al 15 % del moderado coincide con su límite exterior.** Cada subida de su peso dispara una venta y una compra de renta variable: más operaciones, más costes y más pérdida en caídas largas (unos 1,4 puntos en el sintético). Se revisa en el hito 1.4, junto con la regla de venta por límite.
6. **Diferencias de patrimonio pequeñas.** El patrimonio mediano neto a 10 años, con la prima central, es de 33.710 € en el prudente, 34.626 € en el moderado y 35.879 € en el dinámico. La diferencia entre perfiles es del 6 %, unos 2.200 €. Lo que más pesa son las aportaciones. Elegir perfil es sobre todo elegir cuánta caída soportas.
7. **Pendiente del titular.** Elegir el perfil. `config/risk_limits.yaml` recoge la banda del moderado. Adoptar el prudente o el dinámico exige cambiar ese fichero, solo con tu confirmación expresa.
