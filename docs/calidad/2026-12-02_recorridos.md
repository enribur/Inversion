# Caída diaria con recorridos por mes: validación — 2026-12-02

Generado por `scripts/validacion_recorridos.py` (familia `validacion_motor`), preregistrado en `docs/plan_hito_1_3.md` §3. 100.000 € sin aportaciones, aportaciones con banda, 2010-10-01 a 2026-11-30. Tolerancia: 2 pp frente al motor diario, con los ETFs. La fila de sustitutos es información (cuánto se equivocan en este periodo).

| Mezcla | Recorridos | Caída diaria motor | Caída diaria simulador | Dif. (pp) | Caída mensual simulador | Resultado |
|---|---|---|---|---|---|---|
| 60_40 | ETFs | -23,0 % | -22,8 % | +0.19 | -13,4 % | pasa |
| 60_40 | sustitutos | -23,0 % | -22,4 % | +0.64 | -13,4 % | información |
| cartera_permanente | ETFs | -11,5 % | -12,1 % | -0.63 | -6,5 % | pasa |
| cartera_permanente | sustitutos | -11,5 % | -12,2 % | -0.71 | -6,5 % | información |

## Fuentes de los recorridos por clase

| Clase | Fuente | Meses | Desde | Hasta |
|---|---|---|---|---|
| rv | 60 % S&P 500 + 40 % DAX | 83 | 1980-02 | 1986-12 |
| rv | 60 % S&P 500 + 40 % EuroStoxx 50 | 280 | 1987-01 | 2010-09 |
| rv | EUNL | 199 | 2010-04 | 2026-11 |
| rv | S&P 500 | 88 | 1972-10 | 1980-01 |
| es | IBEX 35 | 422 | 1991-10 | 2026-11 |
| es | como RV: 60 % S&P 500 + 40 % DAX | 83 | 1980-02 | 1986-12 |
| es | como RV: 60 % S&P 500 + 40 % EuroStoxx 50 | 57 | 1987-01 | 1991-09 |
| es | como RV: S&P 500 | 88 | 1972-10 | 1980-01 |
| bonos | SXRP | 158 | 2010-10 | 2026-11 |
| bonos | curva euro 5 años | 108 | 2004-10 | 2016-01 |
| bonos | lineal | 384 | 1972-10 | 2004-09 |
| oro | 4GLD | 226 | 2008-02 | 2026-11 |
| oro | fixing Fráncfort DEM | 315 | 1972-10 | 1998-12 |
| oro | lineal | 1 | 1999-01 | 1999-01 |
| oro | oro USD en EUR | 108 | 1999-02 | 2008-01 |

## Notas

1. **Pasa a la primera ejecución registrada**, en las dos mezclas y con holgura (0,2 y 0,6 pp, frente a una tolerancia de 2 pp). Antes solo se miró la cobertura de fuentes, no ningún resultado.
2. **Los sustitutos (S&P 500 + Europa, curva euro, oro en USD) se equivocan menos de 1 pp en 2010-2026.** Es un indicio de que también sirven antes de los ETFs, aunque no lo demuestra: en los años 70 y 80 no hay nada con qué contrastarlos.
3. **La caída mensual subestimaba mucho:** −13,4 % frente a −22,8 % en el 60/40. Medir la caída diaria directamente era necesario, y lo hace sin margen.
4. **Limitaciones:**
   - antes de 2004 los bonos no tienen recorrido diario;
   - en enero de 1999 el oro tampoco;
   - antes de 1980 la renta variable usa solo el S&P 500;
   - antes de 1991-10, España usa la forma de la renta variable global.
