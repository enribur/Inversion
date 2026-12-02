# Simulador de asignación: validación (hito 1.2) — 2026-12-02

Generado por `scripts/validacion_simulador.py` con los datos conocidos el 2026-12-02T20:15:52+00:00. Familia `validacion_motor` (7 configuraciones registradas en total). Solo mezclas ya vistas en la Fase 0.

## 1. Datos

- Historia mensual en EUR de 1972-10 a 2026-11 (650 meses). España rellenada con la renta variable global en 228 meses (antes de 1991-10).
- Rentabilidades esperadas (ESTIMACIÓN, leídas a la fecha del cálculo): €STR 2,44 %, bono euro a 5 años 3,46 %.
- Volatilidad anual de los bonos 3-7 años: toda la muestra 4,37 %; últimos 10 años 3,48 % (plan §10: la muestra larga es más prudente).
- Medio spread + slippage (pb), periodo de validación: rv 5.5, bonos 22.0, oro 4.5; último año (simulaciones): rv 4.5, es 12.0, bonos 12.0, oro 4.5.

## 2. Simulador frente al motor diario (plan §7a)

2010-10-01 a 2026-11-30, 100 € y 250 €/mes, aportaciones con banda del 7,5 pp, liquidez mínima del 5 %, costes e IRPF. Tolerancias: CAGR < 0,25 pp, caída < 2 pp (ambas a fin de mes), IRPF < 0,2 % del patrimonio final. Los títulos enteros son información.

| Mezcla | Variante | CAGR motor | CAGR simulador | Dif. (pp) | Caída motor | Caída simulador | Dif. (pp) | IRPF motor | IRPF simulador | % patrimonio | Resultado |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 60_40 | fracciones | 7,07 % | 7,01 % | -0.059 | -12,5 % | -12,5 % | +0.00 | 0 € | 0 € | 0.000 | pasa |
| 60_40 | titulos_enteros | 7,06 % | 7,01 % | -0.050 | -12,5 % | -12,5 % | -0.02 | 0 € | 0 € | 0.000 | información |
| cartera_permanente | fracciones | 5,17 % | 4,97 % | -0.200 | -6,9 % | -7,0 % | -0.14 | 843 € | 823 € | 0.025 | pasa |
| cartera_permanente | titulos_enteros | 4,90 % | 4,97 % | +0.074 | -7,0 % | -7,0 % | -0.05 | 832 € | 823 € | 0.011 | información |

En el 60/40 no hay IRPF en ninguno de los dos (no llega a vender en 16 años, los ETFs son de acumulación y la liquidez no pasa de 10.000 €): esa parte de la prueba no dice nada para esa mezcla. La cartera permanente sí vende y la contrasta.

## 3. Margen por medir solo a fin de mes (plan §4)

Motor diario, mismas mezclas, 100.000 € sin aportaciones (con 100 € la comisión mínima hunde el TWR de los primeros meses y falsea la medida).

| Mezcla | Renta variable | Caída diaria | Caída a fin de mes | Margen |
|---|---|---|---|---|
| 60_40 | 60 % | -23,0 % | -13,3 % | 9,71 % |
| cartera_permanente | 25 % | -11,5 % | -6,8 % | 4,77 % |

Recta: margen = 1,25 % + 0.141 × peso de renta variable (con un 50 %: 8,30 %).

**Advertencia:** las dos caídas diarias son de marzo de 2020, un desplome que se recuperó en parte antes de fin de mes. En crisis lentas (2008, 2022) la diferencia diaria-mensual es mucho menor. Sumar este margen a todas las trayectorias es muy prudente y domina la probabilidad de superar el límite (ver §5, con y sin margen). Es una decisión del titular antes del preregistro del hito 1.3.

## 4. Calibración del generador (plan §7b)

60/40 con la política del titular. Ventanas históricas de 10 años: 531 (solapadas; n efectivo = 5.4 ventanas sin solape). Proporción con caída mayor que el 25 %: 37,1 %; intervalo de confianza del 95 % (Wilson): 10,9 % a 74,0 %.

| Bloques | Probabilidad del bootstrap sin desmediar | ¿Dentro del intervalo? |
|---|---|---|
| 12-24 | 23,5 % | sí |
| 36 | 26,8 % | sí |

Resultado: pasa. Con solo unas 5 ventanas independientes el intervalo es muy ancho: la prueba solo detectaría un generador muy desviado. Que el bootstrap quede por debajo de la proporción histórica indica que tiende a infravalorar las crisis largas: por eso mandan los escenarios de crisis y la peor longitud de bloque.

## 5. Mezclas ya vistas (PREDICCIÓN, condicionada a las rentabilidades declaradas)

10.000 trayectorias de 10 años, 100 € y 250 €/mes (aportado: 29.850 €). Probabilidad de que la caída del TWR supere el 25 %, con el margen de §3 y sin él.

| Mezcla | Prima | Bloques | P(caída > límite) con margen | Sin margen | Caída mediana (con margen) | Patrimonio p5 | p50 | p95 | p50 real | p50 tras IRPF latente |
|---|---|---|---|---|---|---|---|---|---|---|
| 60_40 | 2,0 % | 12-24 | 79,7 % | 39,9 % | -32,8 % | 26.262 € | 37.122 € | 51.248 € | 30.453 € | 35.721 € |
| 60_40 | 2,0 % | 36 | 76,0 % | 38,3 % | -32,7 % | 27.011 € | 37.181 € | 51.651 € | 30.501 € | 35.761 € |
| 60_40 | 3,5 % | 12-24 | 76,5 % | 35,3 % | -31,8 % | 27.324 € | 38.806 € | 53.826 € | 31.835 € | 37.045 € |
| 60_40 | 3,5 % | 36 | 72,9 % | 35,3 % | -31,8 % | 28.116 € | 38.871 € | 54.226 € | 31.888 € | 37.096 € |
| 60_40 | 5,0 % | 12-24 | 74,0 % | 31,2 % | -31,1 % | 28.400 € | 40.580 € | 56.605 € | 33.289 € | 38.446 € |
| 60_40 | 5,0 % | 36 | 70,2 % | 32,3 % | -31,3 % | 29.258 € | 40.614 € | 56.994 € | 33.318 € | 38.475 € |
| cartera_permanente | 2,0 % | 12-24 | 14,3 % | 4,5 % | -18,8 % | 28.376 € | 34.271 € | 42.864 € | 28.114 € | 33.465 € |
| cartera_permanente | 2,0 % | 36 | 12,6 % | 4,0 % | -18,6 % | 28.266 € | 34.033 € | 42.585 € | 27.919 € | 33.271 € |
| cartera_permanente | 3,5 % | 12-24 | 10,8 % | 3,2 % | -18,2 % | 28.898 € | 34.940 € | 43.750 € | 28.663 € | 34.005 € |
| cartera_permanente | 3,5 % | 36 | 9,5 % | 2,6 % | -18,0 % | 28.795 € | 34.704 € | 43.394 € | 28.470 € | 33.813 € |
| cartera_permanente | 5,0 % | 12-24 | 8,3 % | 2,3 % | -17,7 % | 29.397 € | 35.634 € | 44.677 € | 29.232 € | 34.579 € |
| cartera_permanente | 5,0 % | 36 | 6,9 % | 1,7 % | -17,4 % | 29.312 € | 35.391 € | 44.332 € | 29.033 € | 34.368 € |

Tiempo por mezcla (el más lento): 4.3 s (objetivo: < 30 s).

## 6. Escenarios de crisis (rentabilidades reales; partiendo de 30.000 € con la renta variable en el borde de la banda)

| Mezcla | Escenario | Caída TWR | Con margen | Caída en euros (información) |
|---|---|---|---|---|
| 60_40 | 1973-74 | -35,4 % | -45,2 % | -21,3 % |
| 60_40 | 1973-74 (oro = liquidez) | -35,4 % | -45,2 % | -21,3 % |
| 60_40 | 2000-03 | -27,4 % | -37,1 % | -11,9 % |
| 60_40 | 2007-09 | -27,3 % | -37,0 % | -16,3 % |
| 60_40 | 2022 | -11,7 % | -21,4 % | -7,0 % |
| 60_40 | sintético (RV −55 %, bonos −15 % en 18 meses) | -40,8 % | -50,5 % | -29,3 % |
| cartera_permanente | 1973-74 | -11,0 % | -15,8 % | -6,6 % |
| cartera_permanente | 1973-74 (oro = liquidez) | -13,5 % | -18,3 % | -5,1 % |
| cartera_permanente | 2000-03 | -10,5 % | -15,3 % | -5,1 % |
| cartera_permanente | 2007-09 | -8,8 % | -13,5 % | -3,4 % |
| cartera_permanente | 2022 | -5,3 % | -10,1 % | -2,7 % |
| cartera_permanente | sintético (RV −55 %, bonos −15 % en 18 meses) | -21,1 % | -25,9 % | -7,8 % |

## 7. Notas

1. **Validación frente al motor: pasa** en las dos mezclas, en la primera ejecución registrada. Antes hubo ejecuciones de depuración sin registro, que encontraron dos fallos reales: el motor no guardaba la liquidez objetivo de la mezcla, y la propuesta de coste medio para el IRPF se sustituyó por FIFO (`docs/plan_hito_1_2.md` §12). No se tocó ninguna tolerancia.
2. **Calibración: pasa, pero es una prueba débil.** El bootstrap da menos caídas grandes que la historia: 23-27 % frente a 37 %. Es un indicio de que infravalora las crisis largas. Los escenarios de crisis deben ser la restricción principal.
3. **Margen diario-mensual (decisión pendiente).** Sale de un único episodio, marzo de 2020, y sumado a todo multiplica la probabilidad de superar el límite (60/40: del 35 % al 77 %). Alternativas para decidir antes del 1.3:
   - (a) mantenerlo tal cual: muy prudente;
   - (b) aplicarlo solo a las crisis rápidas;
   - (c) aplicar la mitad.
   Mi recomendación irá con el plan del 1.3.
4. **Comisión mínima con poco capital.** Los 3 € por compra pesan en el TWR de los primeros meses (3 % de la primera compra de 100 €). Esa caída es de costes, no de mercado, pero cuenta en la caída máxima de las trayectorias. Se estudia en el hito 1.4 (frecuencia de compra).
5. **El 60/40 no cabe en el límite del −25 %** en ninguna variante: ni en las crisis históricas (−27 % a −35 % sin margen) ni en el sintético. La cartera permanente sí cabe en todas, salvo el sintético con margen (−25,9 %). Es coherente con haber bajado el techo de la renta variable al 50 %.
