# Validación diferencial de las variantes operativas — 2026-12-03

Generado por `scripts/validacion_diferencial.py` (familia `validacion_motor`), preregistrado en `docs/plan_hito_1_4.md` (§6.2 y fallo 7). Mezcla moderada con límites, 2010-10-01 a 2026-11-30, 100 € + 250 €/mes, con fracciones. La diferencia es la del patrimonio final frente a la opción actual (tarifa fija, compra mensual, efectivo).

**Tolerancias absolutas del 1.2:** ALGUNA FALLA. **Mayor error diferencial:** 2,53 %. **Umbral de adopción** (el mayor entre el 0,3 % y dos veces el error): **5,06 %** del patrimonio.

| Variante | CAGR motor | CAGR simulador | Dif. (pp) | Patrimonio final motor | Patrimonio final simulador | Δ motor | Δ simulador | Error diferencial | 1.2 |
|---|---|---|---|---|---|---|---|---|---|
| actual | 4,95 % | 4,90 % | -0.057 | 78.662 € | 78.194 € | 0,00 % | 0,00 % | 0,00 % | pasa |
| umbral_1000 | 4,83 % | 4,86 % | +0.025 | 77.302 € | 78.821 € | -1,73 % | 0,80 % | 2,53 % | pasa |
| monetario | 5,15 % | 4,71 % | -0.439 | 79.119 € | 78.462 € | 0,58 % | 0,34 % | 0,24 % | FALLA |
| escalonada | 5,31 % | 5,23 % | -0.080 | 79.383 € | 78.744 € | 0,92 % | 0,70 % | 0,21 % | pasa |
| escalonada_umbral_500 | 5,09 % | 5,33 % | +0.236 | 77.530 € | 78.958 € | -1,44 % | 0,98 % | 2,42 % | FALLA |

## Notas

1. **Resultado según la regla preregistrada:** el mayor error diferencial es del 2,53 % (umbral de 1.000 €), así que el umbral de adopción queda en el **5,06 %** del patrimonio. Ninguna variante operativa se acerca a esa mejora (todas están en torno al ±1 %), así que con esta regla se quedaría la opción actual.
2. **Tarifa escalonada: los dos lados coinciden** en el signo y el tamaño (+0,92 % en el motor, +0,70 % en el simulador; error 0,21 %). Es la única variante con un efecto robusto: menos comisión por orden, sin cambiar las órdenes.
3. **Umbral de compra: el efecto en una sola historia es caótico,** no un error de código. Diagnóstico (scripts de depuración, sin registrar):
   - Sin límites, con la mezcla moderada: umbral de 500 € → motor +0,28 %, simulador −1,55 %; umbral de 1.000 € → motor +1,73 %, simulador +1,98 %. Con límites, los signos se invierten. Con el 60/40 sin límites, los dos lados coinciden (error de 0,2-0,3 %).
   - El umbral cambia a qué clase va cada compra grande y cuándo saltan las ventas por banda y por límite (con 1.000 € el motor hace 37 compras en 16 años, 6 de renta variable, y 28 ventas de oro por el límite). Pequeñas diferencias de precio y de fecha de ejecución entre el motor (diario, al día siguiente) y el simulador (mensual) cambian toda la secuencia.
   - El ahorro de comisiones es real y coincide en los dos lados (445 € en el motor, 462 € en el simulador, un 0,6 % del patrimonio final), pero queda por debajo de ese ruido de trayectoria (±2 %).
   - La remuneración del efectivo es la misma en los dos lados, y el efectivo extra a fin de año con el umbral es pequeño (0-800 €): no explica la diferencia.
4. **Monetario: falla la tolerancia absoluta de CAGR** (−0,44 pp) pero la diferencia de patrimonio coincide (error 0,24 %). La clase monetaria del simulador reproduce XEON (0,50 % frente a 0,54 % anual en 2010-2026). El fallo se concentra en 2011 (motor +2,64 pp, simulador −2,22 pp frente a la variante actual), cuando la cartera vale unos 3.000 € y una compra de 250 € a una clase u otra mueve mucho la TWR. Es ruido de cartera pequeña.
5. **Lo que muestra:** una sola historia de 16 años no distingue variantes operativas cuyo efecto esperado es menor del 1 %. Para validar el umbral haría falta medir la diferencia promediando muchas trayectorias reales (por ejemplo, empezando en cada mes de 2010 a 2016) en el motor y en el simulador. Cambiar la regla preregistrada exige la aprobación del titular y se declara.
