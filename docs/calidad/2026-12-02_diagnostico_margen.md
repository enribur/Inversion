# Diagnóstico del margen diario-mensual (previo al hito 1.3) — 2026-12-02

Generado por `scripts/diagnostico_margen.py` (familia `fase1_diagnostico`). Carteras de w de renta variable y (1 − w) de un activo sin rentabilidad, reequilibradas cada día: aíslan la parte de la caída que se pierde al medir solo a fin de mes. No son mezclas candidatas.

## 1. Crisis una a una (caída de la renta variable sola)

| Índice | Pico | Mínimo | Caída diaria | Caída a fin de mes | Diferencia | Cociente |
|---|---|---|---|---|---|---|
| SP500 | 1929-09-16 | 1932-06-01 | -86,2 % | -86,1 % | 0,1 % | 1.00 |
| SP500 | 1956-08-03 | 1957-10-22 | -21,5 % | -19,4 % | 2,0 % | 1.10 |
| SP500 | 1961-12-12 | 1962-06-26 | -28,0 % | -24,6 % | 3,3 % | 1.14 |
| SP500 | 1966-02-09 | 1966-10-07 | -22,2 % | -18,6 % | 3,6 % | 1.19 |
| SP500 | 1968-11-29 | 1970-05-26 | -36,1 % | -32,9 % | 3,2 % | 1.10 |
| SP500 | 1973-01-11 | 1974-10-03 | -48,2 % | -47,2 % | 1,0 % | 1.02 |
| SP500 | 1980-11-28 | 1982-08-12 | -27,1 % | -23,8 % | 3,3 % | 1.14 |
| SP500 | 1987-08-25 | 1987-12-04 | -33,5 % | -31,6 % | 1,9 % | 1.06 |
| SP500 | 2000-03-24 | 2002-10-09 | -49,1 % | -46,6 % | 2,5 % | 1.05 |
| SP500 | 2007-10-09 | 2009-03-09 | -56,8 % | -53,0 % | 3,7 % | 1.07 |
| SP500 | 2020-02-19 | 2020-03-23 | -33,9 % | -23,7 % | 10,3 % | 1.43 |
| SP500 | 2022-01-03 | 2022-10-12 | -25,4 % | -25,2 % | 0,2 % | 1.01 |
| DAX | 1986-04-17 | 1988-01-28 | -41,3 % | -41,0 % | 0,3 % | 1.01 |
| DAX | 1990-03-30 | 1991-01-16 | -32,8 % | -32,2 % | 0,6 % | 1.02 |
| DAX | 1998-07-20 | 1998-10-08 | -36,9 % | -27,5 % | 9,4 % | 1.34 |
| DAX | 2000-03-07 | 2003-03-12 | -72,7 % | -69,9 % | 2,7 % | 1.04 |
| DAX | 2007-07-16 | 2009-03-06 | -54,8 % | -52,6 % | 2,2 % | 1.04 |
| DAX | 2015-04-10 | 2016-02-11 | -29,3 % | -23,3 % | 6,0 % | 1.26 |
| DAX | 2018-01-23 | 2018-12-27 | -23,4 % | -22,1 % | 1,3 % | 1.06 |
| DAX | 2020-02-19 | 2020-03-18 | -38,8 % | -27,9 % | 10,8 % | 1.39 |
| DAX | 2022-01-05 | 2022-09-29 | -26,4 % | -25,5 % | 0,9 % | 1.03 |
| EUROSTOXX50_NETO | 1987-08-07 | 1987-11-10 | -35,9 % | -33,7 % | 2,2 % | 1.06 |
| EUROSTOXX50_NETO | 1990-07-20 | 1991-01-14 | -27,5 % | -25,3 % | 2,2 % | 1.09 |
| EUROSTOXX50_NETO | 1998-07-20 | 1998-10-08 | -34,0 % | -27,1 % | 6,9 % | 1.25 |
| EUROSTOXX50_NETO | 2000-03-06 | 2003-03-12 | -64,6 % | -61,0 % | 3,6 % | 1.06 |
| EUROSTOXX50_NETO | 2015-04-13 | 2016-02-11 | -28,4 % | -21,8 % | 6,6 % | 1.30 |
| EUROSTOXX50_NETO | 2020-02-19 | 2020-03-18 | -38,2 % | -27,8 % | 10,4 % | 1.38 |
| EUROSTOXX50_NETO | 2021-11-16 | 2022-09-29 | -23,7 % | -22,8 % | 0,9 % | 1.04 |

## 2. Ventanas de 10 años (una por año de inicio)

Diferencia = caída a fin de mes − caída diaria (pp). Cociente = diaria / mensual.

| Índice | Renta variable | Ventanas | Dif. mediana | Dif. p75 | Dif. p90 | Dif. máx. | Cociente mediano | Cociente p75 | Cociente p90 | Cociente máx. |
|---|---|---|---|---|---|---|---|---|---|---|
| SP500 | 25 % | 90 | 1,2 % | 1,5 % | 2,1 % | 4,6 % | 1.15 | 1.21 | 1.31 | 1.97 |
| SP500 | 40 % | 90 | 1,8 % | 2,2 % | 3,1 % | 7,0 % | 1.14 | 1.20 | 1.30 | 1.91 |
| SP500 | 60 % | 90 | 2,4 % | 3,1 % | 4,2 % | 9,7 % | 1.13 | 1.18 | 1.29 | 1.83 |
| SP500 | 100 % | 90 | 3,3 % | 4,2 % | 5,7 % | 13,9 % | 1.11 | 1.16 | 1.27 | 1.70 |
| DAX | 25 % | 37 | 2,3 % | 3,1 % | 4,8 % | 4,8 % | 1.13 | 1.28 | 1.74 | 1.74 |
| DAX | 40 % | 37 | 3,1 % | 4,6 % | 7,2 % | 7,2 % | 1.12 | 1.27 | 1.70 | 1.70 |
| DAX | 60 % | 37 | 4,2 % | 6,2 % | 9,9 % | 9,9 % | 1.10 | 1.25 | 1.65 | 1.65 |
| DAX | 100 % | 37 | 4,4 % | 8,0 % | 13,8 % | 13,8 % | 1.06 | 1.22 | 1.55 | 1.55 |
| EUROSTOXX50_NETO | 25 % | 31 | 2,7 % | 3,8 % | 4,5 % | 4,5 % | 1.15 | 1.51 | 1.68 | 1.68 |
| EUROSTOXX50_NETO | 40 % | 31 | 3,7 % | 5,6 % | 6,7 % | 6,7 % | 1.13 | 1.50 | 1.64 | 1.64 |
| EUROSTOXX50_NETO | 60 % | 31 | 4,5 % | 7,5 % | 9,2 % | 9,2 % | 1.11 | 1.48 | 1.60 | 1.60 |
| EUROSTOXX50_NETO | 100 % | 31 | 4,7 % | 10,4 % | 12,9 % | 12,9 % | 1.08 | 1.44 | 1.51 | 1.51 |

## 3. La comisión mínima en la caída del TWR (60/40, prima 3,5 %, bloques 12-24)

| Variante | P(caída > 25 %) sin margen | Caída mediana |
|---|---|---|
| comisión mínima 3 €, desde el mes 1 | 35,3 % | -22,1 % |
| comisión mínima 3 €, desde el mes 13 | 28,1 % | -21,0 % |
| sin comisión mínima (0,05 %), desde el mes 1 | 30,7 % | -21,4 % |

## 4. Notas

1. **El margen del hito 1.2 (9,7 pp con un 60 % de renta variable) es el peor caso de toda la historia, no el típico.** Coincide con la diferencia máxima de las ventanas de 10 años de los tres índices (9,2-9,9 pp). La mediana es de 2,4-4,5 pp.
2. **Las crisis profundas, las que rompen el límite, son lentas:** 1973-74, 2000-03, 2008 y 2022. En ellas la caída diaria es solo 1,02-1,07 veces la mensual. La diferencia grande aparece en los desplomes rápidos: 1998, 2015 y 2020, con cocientes de 1,25 a 1,43. Octubre de 1987 dio solo 1,06, porque el mes cerró cerca del mínimo.
3. **Por eso un margen fijo sumado a todo no es la forma correcta:** penaliza igual una caída lenta, en la que no hay diferencia, que una rápida. Propuesta en `docs/plan_hito_1_3.md` §3.
4. **La comisión mínima de 3 € sube la probabilidad de caída del 60/40 de 30,7 % a 35,3 %:** es caída por costes, no por mercado. Medirla desde el mes 13 la baja a 28,1 %, pero entonces se pierden las crisis del primer año, que son riesgo real. Propuesta en el plan, §4.
5. Limitaciones:
   - Las carteras de este diagnóstico tienen renta variable más un activo sin rentabilidad; no incluyen las caídas de los bonos.
   - El DAX y el EuroStoxx se solapan en el tiempo: sus ventanas no son independientes.
