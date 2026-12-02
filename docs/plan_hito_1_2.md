# Plan del hito 1.2 — Simulador de asignación (BORRADOR, revisión 2)

**Estado:** pendiente de aprobación del titular (2026-12-02). Los cambios frente a la revisión 1 están al final.
**Referencia:** `docs/plan_fase1.md` §2 (revisión 4) y §7; `docs/plan_hito_1_1.md` §6.

**Objetivo:** una herramienta que, para una mezcla de clases (por ejemplo, 40/40/10/10), genere miles de trayectorias posibles de 10 años con tu forma real de invertir. Para cada mezcla da:
- el crecimiento: mediana y percentiles;
- la probabilidad de caer más que el límite;
- la caída en cada escenario de crisis.

**Este hito construye y valida la herramienta. No calcula ninguna mezcla candidata:** eso es el hito 1.3, después de fijar las reglas por escrito. Para validarla solo se usan mezclas ya vistas en la Fase 0 (60/40 y cartera permanente), para no contaminar la prueba.

## 1. Datos de entrada

- **Rentabilidades mensuales en EUR** de las clases empalmadas: renta variable global, España, bonos 3-7 años, oro y liquidez. Periodo común desde 1972-10. España desde 1991-10; antes, su parte de la renta variable se rellena con la global (declarado).
- **Rentabilidades esperadas declaradas** (son una estimación, no un hecho; se leen de la base a la fecha del cálculo):
  - Bonos: el tipo actual de la curva euro a 5 años.
  - Liquidez: **lo que de verdad cobrarías.** IBKR no remunera los primeros 10.000 € y prorratea hasta 100.000 € (`config/costes.yaml`). Con tu patrimonio, la liquidez rinde casi 0 % durante años. Un fondo monetario cobraría €STR − 0,1 pp, pero cada compra paga comisión: se compara en el hito 1.4.
  - Oro: €STR − 0,1 pp, sin prima (la referencia de "rentabilidad sin riesgo"; no es tu liquidez).
  - Renta variable: liquidez + prima. La prima vale 2 %, 3,5 % o 5 %, como en el plan de la fase.
- **Costes de hoy:** tarifa fija de IBKR (0,05 %, mínimo 3 €), spread por tramo y slippage de `config/costes.yaml`. Sin cambio de divisa: los ETFs cotizan en euros en Xetra.
- **IRPF:** escala del ahorro de `config/tax.yaml`; ver §3.

## 2. Cómo se generan las trayectorias

- **Bootstrap por bloques desmediado:**
  1. Se le quita a cada clase su media histórica de rentabilidades logarítmicas y se le pone ln(1 + rentabilidad compuesta anual declarada) / 12. Así la **mediana** del crecimiento de cada clase es la declarada; la media aritmética sale algo mayor, como en la realidad.
  2. Se remuestrean bloques de meses consecutivos, **los mismos meses para todas las clases**, para conservar sus correlaciones y sus rachas.
- **Parámetros fijos:**
  - bloques de 12 a 24 meses (longitud aleatoria uniforme), con sensibilidad a bloques de 36;
  - 10.000 trayectorias de 120 meses;
  - semilla fija, así que se puede reproducir;
  - **las mismas trayectorias para todas las mezclas** (números aleatorios comunes): la diferencia entre dos mezclas sale de la mezcla, no del azar del muestreo.
- **Rapidez:** el cálculo va vectorizado sobre las 10.000 trayectorias a la vez (numpy). Objetivo: menos de 30 segundos por mezcla. El hito 1.3 evaluará del orden de cien mezclas con tres primas y tres longitudes de bloque, y un bucle en Python por trayectoria tardaría horas.
- **Por qué desmediado:** así la elección no depende de lo que ganó cada clase en el pasado (los bonos de 1980-2020), solo de su riesgo.

## 3. Tu política, mes a mes

Igual que la regla aprobada en la revisión 4:
1. **Aportación:** 100 € el primer mes y 250 € después.
2. **Compra:** una orden por aportación a la clase más alejada de su peso objetivo, pagando sus costes.
3. **Venta por banda:** si una clase supera su objetivo en más de 7,5 pp, **o supera su límite exterior** de `config/risk_limits.yaml`, se vende lo justo para volver al objetivo. Con lo obtenido se compra lo que esté más por debajo. Sin lo del límite exterior, la regla lo incumpliría: un oro al 10 % podría llegar al 17,5 % con un límite del 15 %, y una renta variable al 45 % al 52,5 % con un techo del 50 %.
4. **Liquidez mínima del 5 %**, siempre.
5. **IRPF:**
   - **Coste medio por clase**, no lotes FIFO: el FIFO no se puede vectorizar, y con compras mensuales pequeñas la diferencia es pequeña. Esa diferencia la mide la validación frente al motor, que sí aplica FIFO. Las ganancias realizadas se netean con las pérdidas del año, con la escala del ahorro, y se pagan en junio del año siguiente con la liquidez.
   - El ETF del IBEX es de distribución: su dividendo (4,3 % supuesto) tributa cada año al 19 %, el primer tramo de la escala del ahorro.
   - **Simplificaciones declaradas:**
     - sin la regla de los dos meses;
     - sin compensar pérdidas de años anteriores;
     - sin otros ingresos del ahorro.

   Las tres juntas hacen el resultado un poco más pesimista.
6. **Al final de los 10 años se informa de dos patrimonios:** el bruto y el que quedaría tras vender todo y pagar el IRPF latente.

## 4. Qué mide cada trayectoria

- **Caída máxima de la rentabilidad (TWR):** es la medida que decidiste para el límite.
- **Margen por medir solo fin de mes:** las caídas medidas con datos mensuales son menores que con datos diarios. Por ejemplo, el desplome de marzo de 2020 se recuperó en parte antes de fin de mes. La diferencia se mide en el periodo con ETFs, con el motor diario y las dos mezclas de validación. Una tiene un 60 % de renta variable y la otra un 25 %, así que **el margen se fija proporcional al peso de la renta variable** (recta por esos dos puntos; nunca negativo). Se suma a cada caída mensual, también en los escenarios de crisis, antes de compararla con el límite.
- **Patrimonio final:** mediana y percentiles 5, 25, 75 y 95, nominal y real (con un 2 % de inflación supuesta).
- **Probabilidad de que la caída supere el límite** en los 10 años, con bloques de 12-24 y de 36 meses. **Manda la peor.** Esta probabilidad sale de 54 años de historia con unas pocas crisis grandes, así que es más imprecisa de lo que parece. Por eso se calcula con varias longitudes de bloque y los escenarios de crisis son la restricción principal.
- **Información, no criterio:** la caída en euros y el peor momento frente a lo aportado.

## 5. Escenarios de crisis (deterministas, con rentabilidades reales, sin desmediar)

- Escenarios:
  - 1973-01 a 1974-12, **dos veces:** con el oro real y con el oro rindiendo como la liquidez. Manda el peor (`docs/plan_hito_1_1.md` §6);
  - 2000-01 a 2003-03;
  - 2007-10 a 2009-03;
  - 2022-01 a 2022-10;
  - **sintético:** renta variable −55 % y bonos −15 % en 18 meses, con oro y liquidez rindiendo como la liquidez.
- **Punto de partida prudente:** la crisis empieza con la renta variable en el **borde de la banda** (objetivo + 7,5 pp), que es donde puede estar justo antes de una caída. El patrimonio de referencia es de 30.000 €, el de dentro de unos 10 años, con tu política durante la crisis.
- **España en 1973-1974:** no hay datos; se usa la renta variable global.

## 6. Cambio en el motor diario: la política nueva

- Nueva política de órdenes `APORTACIONES_CON_BANDA`: compra con las aportaciones a lo más alejado de su peso, y vende solo lo que supere su objetivo en más de la banda (7,5 pp), hasta volver al objetivo.
- **Por qué:** sin ella no se puede validar el simulador, y es la política que se usará en el paper trading.
- **Tests de casos calculados a mano:**
  - sin venta dentro de la banda;
  - venta exacta al salir de ella;
  - la venta genera IRPF;
  - con la venta se compra lo más alejado.

## 7. Validación del simulador (preregistrada, familia `validacion_motor`)

**a) Frente al motor diario.** Con las trayectorias reales de 2010-10 a 2026-11 (sin bootstrap), la misma política y las mismas mezclas (60/40 y cartera permanente). El motor trabaja con **fracciones de título**, como el simulador. Una segunda ejecución con títulos enteros mide aparte lo que cuesta no poder comprar fracciones; es información para el hito 1.4.

| Medida | Tolerancia |
|---|---|
| Diferencia de CAGR | < 0,25 pp (fijada en la revisión 4 del plan de la fase) |
| Diferencia de caída máxima | < 2 pp, antes de sumar el margen de §4 (ídem) |
| IRPF total pagado | Diferencia < 0,2 % del patrimonio final. Con 250 € al mes casi no hay ventas, y un porcentaje sobre un IRPF pequeño sería ruido |

**b) Calibración del generador.** Con el 60/40 (ya visto): la proporción de ventanas históricas de 10 años con caída mayor que el 25 % se compara con la probabilidad que da el bootstrap, esta vez **sin desmediar**, para comparar lo mismo. Deben quedar dentro del intervalo de confianza de la proporción histórica. Si el bootstrap sale claramente más optimista que la historia, el generador infravalora las crisis y no sirve como está.

Si alguna prueba falla, no se ajusta la tolerancia: se busca la causa y se declara.

## 8. Registro

- El simulador exige un `tracker`, igual que el motor. Cada ejecución queda en MLflow y en el registro de ensayos.
- Las validaciones van a `validacion_motor`. Las mezclas candidatas, en el hito 1.3, a `fase1_asignacion`, que se declara entonces.

## 9. Tests

- **Bootstrap:**
  - los bloques son meses consecutivos, iguales para todas las clases;
  - la media simulada converge a la declarada (Monte Carlo);
  - la volatilidad y la correlación se parecen a las históricas;
  - semilla fija, resultado fijo.
- **Política:** casos a mano de compra, venta por banda, liquidez mínima, FIFO, pago de junio y dividendo de España.
- **Escenarios:** reproducen las rentabilidades históricas mes a mes, y la variante del oro rinde como la liquidez.
- **No-lookahead:**
  - envenenar datos posteriores a la fecha del cálculo no cambia nada;
  - las rentabilidades esperadas se leen como se conocían en esa fecha.
- **Margen diario frente a mensual:** test de que se calcula con datos del periodo con ETFs y se aplica a todas las caídas.

## 10. Riesgos y sesgos (dichos ahora, para no descubrirlos después)

| Riesgo | Arreglo |
|---|---|
| El bootstrap no genera crisis más largas que las de la muestra | Bloques de 36 meses como sensibilidad, y escenarios de crisis |
| La volatilidad de los bonos de los años 70 y 80 (tipos del 8-10 %) es mayor que la de hoy | Se acepta: es prudente. Se publica la volatilidad de los bonos de toda la muestra frente a la de los últimos 10 años para ver cuánto pesa. **Alternativa estudiada y descartada:** generar los bonos desde los cambios del tipo de interés, partiendo del tipo actual. Sería más fiel, pero obliga a decidir qué hacer con tipos negativos simulados, y añade parámetros |
| La probabilidad de caída es imprecisa (pocas crisis en la muestra) | Varias longitudes de bloque, manda la peor; crisis deterministas como restricción principal; calibración de §7b |
| La liquidez de IBKR no rinde con menos de 10.000 € | Simulada así; el fondo monetario se compara en el hito 1.4 |
| La correlación entre bonos y acciones cambia de signo según la época | El bootstrap mezcla las dos épocas, y 2022 está entre los escenarios |
| Las rentabilidades esperadas son una predicción | Tres primas; la elección no debería moverse más de un punto de la rejilla |
| La fiscalidad simplificada | Comparada con el motor, que la aplica entera (tolerancia del 10 %) |
| Ver resultados de mezclas nuevas antes de fijar las reglas | Solo 60/40 y cartera permanente en este hito |

## 11. Fuera de este hito

- La rejilla de candidatas y la elección (hito 1.3).
- Frecuencia de compra, número de ETFs y fondos indexados (hito 1.4).
- Modelo de riesgo y VaR (hito 1.5).

## Qué cambió y por qué (frente a la revisión 1)

| Revisión 1 | Revisión 2 | Motivo |
|---|---|---|
| Liquidez al €STR − 0,1 pp | Lo que paga IBKR: nada por los primeros 10.000 € | Era un supuesto falso para tu caso: sin un fondo monetario, que paga comisión en cada compra, la liquidez no rinde |
| Venta solo por la banda de 7,5 pp | También al superar el límite exterior | La banda sola permitía incumplir los límites (oro al 17,5 % con límite del 15 %, renta variable al 52,5 % con techo del 50 %) |
| Trayectorias distintas por mezcla, sin objetivo de rapidez | Las mismas trayectorias para todas; vectorizado, < 30 s por mezcla | Sin números comunes, el azar del muestreo se confunde con la diferencia entre mezclas. Y sin vectorizar, el hito 1.3 tardaría horas |
| Lotes FIFO | Coste medio, con la diferencia medida frente al motor | El FIFO no se vectoriza; el error se acota en la validación |
| Margen diario frente a mensual único | Proporcional al peso de la renta variable | La diferencia entre caída diaria y mensual crece con la renta variable |
| Probabilidad con bloques de 12-24 meses | Bloques de 12-24 y de 36, manda la peor | La probabilidad es imprecisa y no debe aparentar exactitud |
| IRPF: tolerancia del 10 % | 0,2 % del patrimonio final | Un porcentaje sobre un IRPF casi nulo es ruido |
| Validación con títulos enteros o fracciones, sin especificar | Fracciones, y títulos enteros aparte como información | Comparar lo mismo en los dos lados |
| Sin calibrar el generador | Comparación con las ventanas históricas de 10 años del 60/40 | Comprueba que el bootstrap no infravalora las crisis |
| "Media en logaritmos" sin precisar | ln(1 + rentabilidad compuesta anual) / 12: la mediana es la declarada | Evitar sobrestimar el crecimiento por confundir media y mediana |

