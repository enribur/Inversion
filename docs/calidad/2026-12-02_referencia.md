# Estrategias de referencia (hito 0.8, 2026-12-02)

Generado por `uv run python -m inversion.reference.report`; plan preregistrado en
`docs/plan_hito_0_8.md` (commit anterior a la primera ejecución). Registro en MLflow:
experimento `fase0_referencia`. **Validan el sistema, no son recomendaciones**: no se han optimizado.

## 1. Motor frente a cálculo independiente (periodo diario, sin costes)

2011-01-03 a 2026-11-30; 100.000 € sin aportaciones, rebalanceo completo, fracciones.
Criterio: diferencia de CAGR < 0,1 pp/año.

| Estrategia | Motor | Independiente | Diferencia | Resultado |
|---|---:|---:|---:|---|
| 60_40 | 7,82 % | 7,86 % | -0.044 pp | cumple |
| cartera_permanente | 5,83 % | 5,84 % | -0.014 pp | cumple |
| paridad_de_riesgo | 4,35 % | 4,34 % | +0.006 pp | cumple |
| tendencia | 5,61 % | 5,67 % | -0.062 pp | cumple |

## 2. Historia larga (mensual, cálculo vectorizado, sin costes de negociación ni impuestos)

Clases empalmadas (`config/empalmes.yaml`, netas del lastre anual del ETF) y liquidez en EUR
(dinero a un día en Fráncfort hasta 1998, **supuesto**; EONIA y €STR después). Inicio de cada
estrategia: primer mes con todos sus datos y la historia que piden sus reglas.

| Estrategia | Periodo | CAGR | Volatilidad | Caída máxima | Sharpe | Peor año | Rotación anual |
|---|---|---:|---:|---:|---:|---|---:|
| 60_40 | 1972-10 a 2026-11 | 7,16 % | 9,78 % | -36,59 % | 0.37 | 2008 (-21,10 %) | 11,49 % |
| cartera_permanente | 1980-01 a 2026-11 | 6,12 % | 6,27 % | -12,06 % | 0.44 | 1990 (-7,34 %) | 4,13 % |
| paridad_de_riesgo | 1983-01 a 2026-11 | 5,46 % | 4,45 % | -9,51 % | 0.55 | 2022 (-9,51 %) | 13,32 % |
| tendencia | 1981-01 a 2026-11 | 6,75 % | 5,89 % | -9,96 % | 0.58 | 1987 (-5,19 %) | 65,66 % |

**Sin periodos empalmados** (solo meses con los ETFs reales, desde 2010-07):

| Estrategia | CAGR | Volatilidad | Caída máxima | Sharpe |
|---|---:|---:|---:|---:|
| 60_40 | 7,85 % | 7,79 % | -12,79 % | 0.94 |
| cartera_permanente | 5,77 % | 5,31 % | -6,39 % | 0.98 |
| paridad_de_riesgo | 4,58 % | 4,47 % | -9,51 % | 0.90 |
| tendencia | 6,05 % | 6,04 % | -8,43 % | 0.91 |

## 2b. Datos frente a cifras publicadas (`config/referencias_publicadas.yaml`)

Rentabilidad del año natural de cada clase frente a la del proveedor. Se señala |diferencia| > 1 pp.

| Clase | Año | Nuestra | Publicada | Diferencia | |
|---|---|---:|---:|---:|---|
| renta_variable_global | 2012 | 12.45 % | 14.05 % | -1.60 pp | **revisar** |
| renta_variable_global | 2013 | 21.89 % | 21.20 % | +0.69 pp |  |
| renta_variable_global | 2014 | 20.38 % | 19.50 % | +0.88 pp |  |
| renta_variable_global | 2015 | 10.81 % | 10.42 % | +0.39 pp |  |
| renta_variable_global | 2016 | 10.91 % | 10.73 % | +0.18 pp |  |
| renta_variable_global | 2017 | 7.71 % | 7.51 % | +0.20 pp |  |
| renta_variable_global | 2018 | -5.13 % | -4.11 % | -1.02 pp | **revisar** |
| renta_variable_global | 2019 | 31.34 % | 30.02 % | +1.32 pp | **revisar** |
| renta_variable_global | 2020 | 5.48 % | 6.33 % | -0.85 pp |  |
| renta_variable_global | 2021 | 32.71 % | 31.07 % | +1.64 pp | **revisar** |
| renta_variable_global | 2022 | -13.59 % | -12.78 % | -0.81 pp |  |
| renta_variable_global | 2023 | 20.13 % | 19.60 % | +0.53 pp |  |
| renta_variable_global | 2024 | 25.93 % | 26.60 % | -0.67 pp |  |
| renta_variable_global | 2025 | 7.90 % | 6.77 % | +1.13 pp | **revisar** |
| bonos_gobierno_3_7 | 2016 | 1.76 % | 1.71 % | +0.05 pp |  |
| bonos_gobierno_3_7 | 2017 | 0.26 % | 0.20 % | +0.06 pp |  |
| bonos_gobierno_3_7 | 2018 | -0.00 % | 0.11 % | -0.11 pp |  |
| bonos_gobierno_3_7 | 2019 | 2.83 % | 2.84 % | -0.01 pp |  |
| bonos_gobierno_3_7 | 2020 | 1.82 % | 1.85 % | -0.03 pp |  |
| bonos_gobierno_3_7 | 2021 | -1.59 % | -1.66 % | +0.07 pp |  |
| bonos_gobierno_3_7 | 2022 | -12.11 % | -12.22 % | +0.11 pp |  |
| bonos_gobierno_3_7 | 2023 | 5.92 % | 6.09 % | -0.17 pp |  |
| bonos_gobierno_3_7 | 2024 | 2.09 % | 2.20 % | -0.11 pp |  |
| bonos_gobierno_3_7 | 2025 | 2.47 % | 2.37 % | +0.10 pp |  |
| oro | 2025 | 49.32 % | 47.60 % | +1.72 pp | **revisar** |

Diferencia media por clase: renta_variable_global +0.14 pp (14 años); bonos_gobierno_3_7 -0.00 pp (10 años); oro +1.72 pp (1 años).

## 3. Comprobaciones de comportamiento (preregistradas)

| Comprobación | Resultado | Detalle |
|---|---|---|
| 60/40: caída máxima 2000-2003 menor que solo renta variable | cumple | -29.5% frente a -52.7% |
| 60/40: caída máxima 2007-2009 menor que solo renta variable | cumple | -28.6% frente a -48.5% |
| 60/40: en 2022 pierden las dos patas | cumple | renta variable -13.6%, bonos -12.1% |
| Cartera permanente: volatilidad menor que el 60/40 (periodo común) | cumple | 6.3% frente a 9.5% |
| Cartera permanente: caída máxima menor que el 60/40 (periodo común) | cumple | -12.1% frente a -29.5% |
| Paridad de riesgo: peso medio de bonos mayor que el de renta variable | cumple | bonos 66%, renta variable 17% |
| Tendencia: exposición media a renta variable menor en 2008 que en 2006 | cumple | 2008 0%, 2006 33% |
| Tendencia: caída máxima menor que pesos iguales en las mismas clases | cumple | -10.0% frente a -17.8% |

## 4. Con costes e impuestos (periodo diario, motor)

Capital grande: rebalanceo completo con banda del 5 %. Caso del titular: 100 € + 250 €/mes, solo
aportaciones (nunca vende: la cartera permanente no se rebalancea y la tendencia no puede salir;
**informativo, no forma parte de la puerta**). TWR: rentabilidad de la estrategia; TIR neta:
la del dinero del titular tras el impuesto latente.

| Estrategia | Prueba | TWR | TIR neta de impuestos | Caída máxima | Costes | Operaciones |
|---|---|---:|---:|---:|---:|---:|
| 60_40 | capital grande, costes ×1 | 7,92 % | 7,92 % | -21,66 % | 620 € | 18 |
| 60_40 | capital grande, costes ×2 | 7,90 % | 7,90 % | -21,66 % | 1241 € | 18 |
| 60_40 | titular, costes ×1, sin IRPF | 7,28 % | 7,79 % | -21,63 % | 639 € | 185 |
| 60_40 | titular, costes ×1, con IRPF | 7,28 % | 6,59 % | -21,63 % | 639 € | 185 |
| 60_40 | titular, costes ×2, con IRPF | 6,65 % | 6,47 % | -21,59 % | 1279 € | 185 |
| cartera_permanente | capital grande, costes ×1 | 5,98 % | 5,98 % | -12,38 % | 291 € | 11 |
| cartera_permanente | capital grande, costes ×2 | 5,97 % | 5,97 % | -12,37 % | 583 € | 11 |
| cartera_permanente | titular, costes ×1, sin IRPF | 5,31 % | 6,89 % | -12,48 % | 98 € | 10 |
| cartera_permanente | titular, costes ×1, con IRPF | 5,31 % | 5,80 % | -12,48 % | 98 € | 10 |
| cartera_permanente | titular, costes ×2, con IRPF | 5,04 % | 5,77 % | -12,50 % | 197 € | 10 |
| paridad_de_riesgo | capital grande, costes ×1 | 4,28 % | 4,28 % | -10,71 % | 980 € | 49 |
| paridad_de_riesgo | capital grande, costes ×2 | 4,22 % | 4,22 % | -10,69 % | 1946 € | 48 |
| paridad_de_riesgo | titular, costes ×1, sin IRPF | 4,68 % | 4,94 % | -10,24 % | 622 € | 180 |
| paridad_de_riesgo | titular, costes ×1, con IRPF | 4,68 % | 4,10 % | -10,24 % | 622 € | 180 |
| paridad_de_riesgo | titular, costes ×2, con IRPF | 4,23 % | 3,93 % | -10,11 % | 1241 € | 180 |
| tendencia | capital grande, costes ×1 | 5,51 % | 5,51 % | -14,18 % | 5462 € | 72 |
| tendencia | capital grande, costes ×2 | 5,26 % | 5,26 % | -14,15 % | 10712 € | 73 |
| tendencia | titular, costes ×1, sin IRPF | 7,63 % | 8,17 % | -15,42 % | 447 € | 126 |
| tendencia | titular, costes ×1, con IRPF | 7,63 % | 6,93 % | -15,42 % | 447 € | 126 |
| tendencia | titular, costes ×2, con IRPF | 7,33 % | 7,14 % | -14,65 % | 859 € | 122 |

## 5. Notas

**Lo que valida y lo que no.** Valida el motor (cuatro estrategias, diferencia ≤ 0,062 pp/año frente a un
cálculo escrito aparte), los datos de bonos (±0,17 pp frente a la ficha oficial) y que el comportamiento en
las crisis es el conocido. **No** valida ninguna estrategia para invertir: los resultados del periodo con ETFs
(2010-2026) son de un mercado alcista largo y no se han usado para elegir nada.

**Correcciones hechas al ejecutar (antes de ver rentabilidades; solo se miró la diferencia motor/independiente):**
1. Las estrategias del motor leían precios en cuarentena (días sin negociación: el ETF de bonos no negoció
   en el 60-70 % de las sesiones de 2011-2013). Incumplía la regla del proyecto; corregido.
2. "252 sesiones" se aplica como el último año natural (365 días) en las dos implementaciones: con días sin
   negociación, 252 sesiones con negociación llegaban a cubrir tres años. La paridad de riesgo usa la
   volatilidad realizada (√Σr²) de esa ventana, que no se infla cuando una rentabilidad agrupa varios días.
   Aclaración documentada en `src/inversion/reference/rules.py`; la intención preregistrada (un año) no cambia.
3. Bucle infinito del motor en compras fraccionadas con liquidez justa (redondeo que repetía la cantidad):
   corregido con test de regresión.
4. Historia larga: "todo en liquidez" de la tendencia se confundía con "faltan datos" y retrasaba el inicio:
   corregido con test.

**Diferencias con las cifras publicadas.**
- Renta variable (ETF EUNL frente a MSCI World EUR neto): ±1,6 pp en años sueltos y +0,14 pp de media. La
  dispersión anual encaja con el desfase horario (cierre de Xetra a las 17:30 frente al cierre de EE. UU. del
  índice: lo que pasa en las últimas horas del año cae en años distintos). La media positiva pese al TER encaja
  con que el índice neto aplica la retención máxima y un fondo irlandés paga menos. Explicación plausible, **no
  comprobada** con datos diarios del índice (no los tenemos).
- Oro: solo 2025 (+1,7 pp; Xetra-Gold frente al fixing LBMA PM). Contraste débil: no se encontró una tabla
  anual en EUR accesible del World Gold Council.

**Para interpretar la tabla 4.**
- El 60/40 con costes (7,92 %) supera al de la validación sin costes (7,82 %) por dos motivos que no son costes:
  banda de rebalanceo del 5 % (frente a 0 %) y liquidez remunerada con la regla de IBKR (frente al tipo entero).
- La tendencia con capital grande paga ≈ 5.500 € en 16 años: cada cambio mueve un tercio de la cartera y el
  spread estimado del ETF de bonos es alto (poca negociación).
- En el caso del titular nada se vende, así que la cartera permanente y la tendencia **no son esas
  estrategias**: solo dirigen las aportaciones. Su TWR no es comparable.
- Precios de ejecución: con el ETF de bonos sin negociación muchos días, "cierre de la sesión siguiente" es
  optimista en 2010-2018 (el motor ejecuta al último precio válido).

**Supuestos que siguen abiertos:** liquidez anterior a 1999 (tipo interbancario de Fráncfort, no invertible por
un particular); empalmes antes de los ETFs (`docs/calidad/2026-12-02_empalmes.md`); renta variable de EE. UU.
antes de 1990 como mundial (sesgo del mercado ganador); escala del IRPF de 2015 sin confirmar.
