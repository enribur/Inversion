# Asignación estratégica de los tres perfiles (hito 1.3) — 2026-12-02

Generado por `scripts/asignacion_fase1.py` con el preregistro `config/preregistro_fase1.yaml` (commit daa3430ec5), datos conocidos el 2026-12-02T21:06:38+00:00. Familia `fase1_asignacion`: 303 configuraciones registradas. 303 evaluaciones en 130 min.

**Todo lo de este informe es una PREDICCIÓN** condicionada a las rentabilidades declaradas (€STR 2,44 %, bono a 5 años 3,46 %, primas de la renta variable del 2 %, 3,5 % y 5 %), salvo las caídas en las crisis, que usan rentabilidades históricas con tu política.

## 1. Resultado

| Perfil | Límite | Elegida por la regla | Adoptada | Qué la limita |
|---|---|---|---|---|
| prudente | −15 % | ninguna | ninguna | — |
| moderado | −25 % | ninguna | ninguna | — |
| dinamico | −35 % | rv45_bon30_oro10_liq15 (renta variable 45 %, bonos 30 %, oro 10 %, liquidez 15 %) | rv45_bon30_oro10_liq15 (renta variable 45 %, bonos 30 %, oro 10 %, liquidez 15 %) | crisis sintético (RV −55 %, bonos −15 % en 18 meses) (-34.7 % frente a −35 %) |

## 2. Perfil prudente

**Elección a cada prima:** 2,0 %: ninguna; 3,5 %: ninguna; 5,0 %: ninguna.
**Estable entre primas:** no. **Segunda semilla:** ninguna.
**Mitades:** .
- las elecciones de las tres primas se separan: se toma la de la prima del 2 %
- ninguna mezcla cumple las dos restricciones: el sistema se abstiene
- Frente a las alternativas: sin elección: abstención.

## 2. Perfil moderado

**Elección a cada prima:** 2,0 %: ninguna; 3,5 %: ninguna; 5,0 %: ninguna.
**Estable entre primas:** no. **Segunda semilla:** ninguna.
**Mitades:** .
- las elecciones de las tres primas se separan: se toma la de la prima del 2 %
- ninguna mezcla cumple las dos restricciones: el sistema se abstiene
- Frente a las alternativas: sin elección: abstención.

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
| prudente | perfil prudente 25/50/10/15 | 13,8 % | -25,8 % | 34.770 € | no |
| prudente | paridad de riesgo | 7,4 % | -22,0 % | 34.506 € | no |
| prudente | informativa: cartera permanente | 49,9 % | -22,0 % | 34.041 € | no |
| moderado | 40/55/0/5 | 10,7 % | -34,9 % | 36.125 € | no |
| moderado | 50/35/10/5 | 34,6 % | -36,5 % | 36.531 € | no |
| moderado | perfil moderado 40/40/10/10 | 9,5 % | -33,2 % | 35.878 € | no |
| dinamico | 50/35/10/5 | 4,9 % | -37,7 % | 36.654 € | no |
| dinamico | perfil dinámico 60/25/10/5 | 18,8 % | -41,7 % | 37.130 € | no |

## 4. Registro y sobreajuste (informan, no deciden)

Serie histórica real de cada (mezcla, perfil) de la rejilla, en exceso de liquidez. Mejor Sharpe: rv25_bon60_oro10_liq5@prudente (0.146 mensual). N bruto 295, N efectivo 11. PSR 1.000; Deflated Sharpe con N bruto 0.994 y con N efectivo 0.999; PBO 0.28.

Con rentabilidades declaradas, la elección no busca el mejor Sharpe histórico sino el riesgo que cabe; estas cifras miden cuánto podría engañar la historia si se eligiera por ella.

## 5. Notas

1. **Ejecución única, tal como se preregistró** (commit daa3430). No se ha repetido ni se ha cambiado nada después de ver los resultados.
2. **Prudente y moderado se abstienen por una sola restricción: el escenario sintético** (renta variable −55 % y bonos −15 % a la vez en 18 meses). Ninguna de sus 185 unidades lo supera. La restricción de probabilidad sí la cumplen 9 unidades del prudente y 27 del moderado. En todas las unidades de los tres perfiles, el sintético es la peor crisis.
3. **Es aritmética, no un fallo del simulador.** La crisis empieza con la renta variable en el borde de su banda (objetivo + 7,5 pp), que es el peor estado real que permite tu política antes de vender. Los bonos, que son el lastre de los perfiles prudentes, caen a la vez.
   - Prudente: con el mínimo de la rejilla (15 % de renta variable, al menos 45 % de bonos) la pérdida estática ya es de un 18,5 %, más que el −15 %.
   - Moderado: con el 30 % de renta variable, empezar en el 37,5 % ya resta un 20,6 % y los bonos otro 4 %, antes del recorrido diario.
   - Ninguna mezcla de la rejilla podía cumplir. **La revisión del plan debió hacer esta cuenta y no la hizo.** El aviso previo (§6) apuntaba al perfil dinámico, y era al revés.
4. **Dinámico: 45 / 30 / 10 / 15**, el suelo de su banda.
   - Es estable entre primas, entre semillas y entre mitades.
   - Lo limita el sintético (−34,7 % frente a −35 %).
   - Ninguna alternativa de control cumple su límite.
   - Sin el sintético, la regla elegiría 50 / 40 / 5 / 5 (solo información).
5. **La caída diaria importa.** Con el margen fijo del hito 1.2, la probabilidad de la mezcla dinámica sería del 8,3 % (no cumpliría). Con los recorridos diarios es del 2,9 %. Con la comisión mínima de 3 € también en el riesgo, sube al 4,3 % y sigue por debajo del 5 %.
6. **Sobreajuste.** PBO 0,28. N efectivo 11 de 295. La elección no se hace por Sharpe histórico, así que estas cifras solo informan.
7. **Límites de los perfiles.** `config/risk_limits.yaml` recoge los del moderado (renta variable del 30 al 50 %). El dinámico usa su propia banda (45-70 %), como dice el plan. Adoptarlo exigiría añadir sus límites a ese fichero, con confirmación expresa del titular.
8. **Presentación del informe.** Cuando un perfil se abstiene, la plantilla muestra «Estable: no» y una nota sobre primas que no se aplica, porque no hubo elección a ninguna prima.
