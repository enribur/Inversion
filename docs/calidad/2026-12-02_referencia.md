# Estrategias de referencia (hito 0.8, 2026-12-02)

Generado por `uv run python -m inversion.reference.report`; plan preregistrado en
`docs/plan_hito_0_8.md` (commit anterior a la primera ejecución). Registro en MLflow:
experimento `fase0_referencia`. **Validan el sistema, no son recomendaciones**: no se han optimizado.

## 1. Motor frente a cálculo independiente (periodo diario, sin costes)

2011-01-03 a 2026-11-30; 100.000 € sin aportaciones, rebalanceo completo, fracciones.
Criterio preregistrado: diferencia de CAGR < 0,1 pp/año.
Criterios añadidos tras la auditoría del 2026-12-02 (la CAGR sola no detectaba un día de
lookahead ni cinco sesiones de retraso): mismos pesos en cada decisión y diferencia de
rentabilidad anual < 0,5 pp en todos los años. El cálculo independiente ya no comparte
reglas ni lector de datos con el motor (`reference/independent.py`).

Diagnóstico, **no criterio**: decisiones en las que la mayor operación se ejecuta otro día. El
motor dimensiona las órdenes con los precios de la decisión y el independiente con los de la
ejecución; cuando dos operaciones son de tamaño parecido y una clase no tiene precio válido
(bonos 2010-2016), la "mayor" cambia de lado. No se convirtió en criterio porque fijar un
umbral después de ver estos datos sería ajustar el examen hasta aprobarlo. Los tests de
errores sembrados (`tests/unit/test_independent_power.py`) muestran que detecta un retraso.

| Estrategia | Motor | Independiente | Diferencia CAGR | Máx. diferencia anual | Pesos distintos | Resultado | Día de ejecución distinto (diagnóstico) |
|---|---:|---:|---:|---:|---:|---|---:|
| 60_40 | 7,82 % | 7,83 % | -0.015 pp | 0.102 pp | 0 de 191 | cumple | 6 de 191 |
| cartera_permanente | 5,83 % | 5,84 % | -0.016 pp | 0.074 pp | 0 de 16 | cumple | 0 de 16 |
| paridad_de_riesgo | 4,35 % | 4,35 % | -0.004 pp | 0.145 pp | 0 de 191 | cumple | 6 de 191 |
| tendencia | 5,61 % | 5,60 % | +0.012 pp | 0.187 pp | 0 de 191 | cumple | 6 de 191 |

## 2. Historia larga (mensual, cálculo vectorizado, sin impuestos)

Clases empalmadas (`config/empalmes.yaml`, netas del lastre anual del ETF) y liquidez en EUR
(dinero a un día en Fráncfort hasta 1998, **supuesto**; EONIA y €STR después). Inicio de cada
estrategia: primer mes con todos sus datos y la historia que piden sus reglas.

| Estrategia | Periodo | CAGR | CAGR neta de costes | Volatilidad | Caída máxima | Sharpe | Peor año | Rotación anual |
|---|---|---:|---:|---:|---:|---:|---|---:|
| 60_40 | 1972-10 a 2026-11 | 7,48 % | 7,45 % | 9,79 % | -36,37 % | 0.40 | 2008 (-20,94 %) | 10,54 % |
| cartera_permanente | 1972-10 a 2026-11 | 6,86 % | 6,84 % | 6,48 % | -11,11 % | 0.48 | 1990 (-6,69 %) | 4,58 % |
| paridad_de_riesgo | 1975-10 a 2026-11 | 6,74 % | 6,70 % | 4,91 % | -9,51 % | 0.65 | 2022 (-9,51 %) | 12,72 % |
| tendencia | 1973-10 a 2026-11 | 8,47 % | 8,29 % | 6,50 % | -10,33 % | 0.74 | 2022 (-4,98 %) | 113,65 % |

Costes de negociación de la historia larga (hito 0.9): rv 10 pb, bonos 10 pb, oro 20 pb por unidad negociada, compra inicial incluida; tarifas de hoy aplicadas a todo el histórico.

**Desde el lanzamiento del último ETF** (2010-10). No está libre de empalmes: los
meses en que el ETF no tiene rentabilidad fiable (huecos de precios, sesiones bloqueadas) se
rellenan con la referencia (auditoría 2026-12-02). Meses rellenados por clase: rv 0, bonos 29, oro 0.

| Estrategia | CAGR | Volatilidad | Caída máxima | Sharpe |
|---|---:|---:|---:|---:|
| 60_40 | 8,08 % | 7,84 % | -12,79 % | 0.96 |
| cartera_permanente | 6,03 % | 5,22 % | -6,32 % | 1.04 |
| paridad_de_riesgo | 4,81 % | 4,47 % | -9,51 % | 0.95 |
| tendencia | 6,29 % | 5,94 % | -8,43 % | 0.97 |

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
| bonos_gobierno_3_7 | 2016 | 1.82 % | 1.71 % | +0.11 pp |  |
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

Diferencia media por clase: renta_variable_global +0.14 pp (14 años); bonos_gobierno_3_7 +0.00 pp (10 años); oro +1.72 pp (1 años).

## 3. Comprobaciones de comportamiento (preregistradas)

| Comprobación | Resultado | Detalle |
|---|---|---|
| 60/40: caída máxima 2000-2003 menor que solo renta variable | cumple | -28.8% frente a -52.7% |
| 60/40: caída máxima 2007-2009 menor que solo renta variable | cumple | -28.4% frente a -48.5% |
| 60/40: en 2022 pierden las dos patas | cumple | renta variable -13.6%, bonos -12.1% |
| Cartera permanente: volatilidad menor que el 60/40 (periodo común) | cumple | 6.5% frente a 9.8% |
| Cartera permanente: caída máxima menor que el 60/40 (periodo común) | cumple | -11.1% frente a -36.4% |
| Paridad de riesgo: peso medio de bonos mayor que el de renta variable | cumple | bonos 67%, renta variable 17% |
| Tendencia: exposición media a renta variable menor en 2008 que en 2006 | cumple | 2008 0%, 2006 33% |
| Tendencia: caída máxima menor que pesos iguales en las mismas clases | cumple | -10.3% frente a -16.7% |

## 4. Con costes e impuestos (periodo diario, motor)

Capital grande: rebalanceo completo con banda del 5 %. Caso del titular: 100 € + 250 €/mes, solo
aportaciones (nunca vende: la cartera permanente no se rebalancea y la tendencia no puede salir;
**informativo, no forma parte de la puerta**). TWR: rentabilidad de la estrategia; TIR neta:
la del dinero del titular tras el impuesto latente.

| Estrategia | Prueba | TWR | TIR neta de impuestos | Caída máxima | Costes | Operaciones |
|---|---|---:|---:|---:|---:|---:|
| 60_40 | capital grande, costes ×1 | 7,84 % | 7,84 % | -21,67 % | 2285 € | 18 |
| 60_40 | capital grande, costes ×2 | 7,63 % | 7,63 % | -22,19 % | 4269 € | 16 |
| 60_40 | titular, costes ×1, sin IRPF | 7,29 % | 7,82 % | -21,54 % | 657 € | 185 |
| 60_40 | titular, costes ×1, con IRPF | 7,29 % | 6,62 % | -21,54 % | 657 € | 185 |
| 60_40 | titular, costes ×2, con IRPF | 6,61 % | 6,48 % | -21,66 % | 1310 € | 185 |
| cartera_permanente | capital grande, costes ×1 | 5,86 % | 5,86 % | -12,29 % | 782 € | 11 |
| cartera_permanente | capital grande, costes ×2 | 5,81 % | 5,81 % | -12,30 % | 1557 € | 11 |
| cartera_permanente | titular, costes ×1, sin IRPF | 4,38 % | 5,85 % | -11,25 % | 101 € | 15 |
| cartera_permanente | titular, costes ×1, con IRPF | 4,38 % | 4,89 % | -11,25 % | 101 € | 15 |
| cartera_permanente | titular, costes ×2, con IRPF | 4,11 % | 4,86 % | -11,19 % | 194 € | 14 |
| paridad_de_riesgo | capital grande, costes ×1 | 4,20 % | 4,20 % | -10,67 % | 2127 € | 48 |
| paridad_de_riesgo | capital grande, costes ×2 | 4,04 % | 4,04 % | -10,73 % | 4012 € | 49 |
| paridad_de_riesgo | titular, costes ×1, sin IRPF | 4,60 % | 4,89 % | -10,06 % | 640 € | 180 |
| paridad_de_riesgo | titular, costes ×1, con IRPF | 4,60 % | 4,06 % | -10,06 % | 640 € | 180 |
| paridad_de_riesgo | titular, costes ×2, con IRPF | 4,18 % | 3,93 % | -10,10 % | 1281 € | 180 |
| tendencia | capital grande, costes ×1 | 5,04 % | 5,04 % | -15,06 % | 12630 € | 73 |
| tendencia | capital grande, costes ×2 | 4,41 % | 4,41 % | -14,97 % | 23494 € | 73 |
| tendencia | titular, costes ×1, sin IRPF | 6,38 % | 7,63 % | -14,23 % | 390 € | 93 |
| tendencia | titular, costes ×1, con IRPF | 6,38 % | 6,45 % | -14,23 % | 390 € | 93 |
| tendencia | titular, costes ×2, con IRPF | 6,09 % | 6,65 % | -14,36 % | 756 € | 93 |

## 4b. Registro de ensayos y sobreajuste (hito 0.9)

Familia `fase0_referencia`: **4 configuraciones distintas** en el registro de ensayos (solo altas; borradores incluidos; las variantes de sensibilidad y las repeticiones no suman). Coherencia con MLflow, contando runs borrados: 0 runs de MLflow fuera del registro y 0 del registro fuera de MLflow.

Ninguna estrategia de esta familia se elige: estas cifras solo prueban que la cadena funciona. Serie: historia larga mensual neta de costes, en exceso sobre la liquidez, 1975-10 a 2026-11 (614 meses, periodo común a las cuatro).

| Medida | Valor |
|---|---:|
| Mejor Sharpe mensual (de tendencia) | 0.199 (0.69 anualizado) |
| Intentos: bruto / efectivo (agrupación por correlación) | 4 / 2 |
| Sharpe probabilístico (frente a 0) | 1.000 |
| Deflated Sharpe con N bruto | 1.000 |
| Deflated Sharpe con N efectivo | 1.000 |
| PBO (CSCV, 16 bloques) | 0.34 |

## 5. Notas

**Errata (2026-12-02, regenerado tras el hito 1.2).** El motor no guardaba la liquidez objetivo de la mezcla cuando los pesos suman menos de 1: con una sola orden por aportación, toda la liquidez invertible iba a la clase más rezagada. Afectaba a la cartera permanente (25 % de liquidez) y a la tendencia (cuando su señal pasa a liquidez); el 60/40 y la paridad de riesgo invierten el 100 % y no cambian. Corregido en todas las políticas (`src/inversion/backtest/orders.py`). Variantes afectadas, antes → después:

| Estrategia | Prueba | TWR antes | TWR después | Caída antes | Caída después |
|---|---|---:|---:|---:|---:|
| cartera_permanente | titular, costes ×1, con IRPF | 5,27 % | 4,38 % | −12,45 % | −11,25 % |
| cartera_permanente | capital grande, costes ×1 | 5,95 % | 5,86 % | −12,38 % | −12,29 % |
| tendencia | titular, costes ×1, con IRPF | 7,90 % | 6,38 % | −14,71 % | −14,23 % |
| tendencia | capital grande, costes ×1 | 5,07 % | 5,04 % | −14,11 % | −15,06 % |

Con el fallo, la cartera permanente y la tendencia con 100 € y 250 €/mes tenían más bolsa de la que dicen sus reglas: su rentabilidad salía inflada. No cambian la historia larga, el Deflated Sharpe, la PBO ni la validación frente al cálculo independiente (sin costes ni aportaciones, donde las órdenes ya se ajustaban al déficit).


**Lo que valida y lo que no.** Valida el motor: cuatro estrategias con los mismos pesos en las 589
decisiones, diferencia de CAGR ≤ 0,016 pp/año y diferencia anual ≤ 0,19 pp frente a un cálculo que no comparte
código con él. También valida los datos de bonos (±0,11 pp frente a la ficha oficial) y que el comportamiento en
las crisis es el conocido. **No** valida ninguna estrategia para invertir: los resultados del periodo con ETFs
(2010-2026) son de un mercado alcista largo y no se han usado para elegir nada.

**Hito 1.1: oro desde 1971 (antes y después).** El oro pasa a empezar en 1971-08 (fixing de Fráncfort en DM) en lugar de 1979-12. La validación del motor (sección 1) no cambia: usa el periodo con ETFs. Cambia la historia larga de las estrategias con oro:

| Estrategia | Inicio (antes → después) | CAGR | Caída máxima | Sharpe |
|---|---|---|---|---|
| 60/40 (sin oro) | 1972-10 (igual) | 7,48 % (igual) | −36,37 % (igual) | 0,40 (igual) |
| Cartera permanente | 1980-01 → 1972-10 | 6,29 % → 6,86 % | −12,02 % → −11,11 % | 0,46 → 0,48 |
| Paridad de riesgo | 1983-01 → 1975-10 | 5,95 % → 6,74 % | −9,51 % (igual) | 0,65 (igual) |
| Tendencia | 1981-01 → 1973-10 | 6,94 % → 8,47 % | −9,84 % → −10,33 % | 0,61 → 0,74 |

**Advertencia:** la mejora sale casi entera de la subida del oro de los años 70, que fue irrepetible (fin del patrón oro e inflación alta). La tendencia es la que más gana porque la cazó. Por eso el oro sigue fijo en el 10 % en la Fase 1, y el escenario 1973-1974 se calcula también con el oro rindiendo como la liquidez (`docs/plan_hito_1_1.md` §6).

**Cómo leer la sección 4b (hitos 0.9 y 1.1).** Ninguna estrategia de esta familia se elige: estas cifras solo prueban que la cadena funciona. El Deflated Sharpe de 1,000 dice que el mejor Sharpe (0,69 anual, ahora de la tendencia y antes de la paridad de riesgo, 0,64) no se explica por haber probado cuatro estrategias. **No** dice que esa sea la mejor para el futuro. La PBO (0,43 antes de añadir el oro de los 70 y 0,34 después) queda lejos de 0, que sería un ganador claro y estable. Que el "mejor" cambie al añadir ocho años de datos lo confirma: elegir entre las cuatro por su historia sería poco fiable. Para la Fase 1, esto refuerza que la asignación se decida por el riesgo que tolera cada perfil, no por la estrategia que más ganó. Además, la historia larga no es point-in-time (sección 2b y auditoría).

**Auditoría del 2026-12-02 (revisores independientes, seis bloques).** Cambios que afectan a este informe:
1. El cálculo independiente compartía con el motor las reglas (`rules.py`) y el lector de datos (`Market`), y
   el criterio de CAGR < 0,1 pp no detectaba un día de lookahead ni cinco sesiones de retraso (el auditor sembró
   esos errores). Se reescribió (`reference/independent.py`: SQL propio y pandas, reglas desde el texto del
   plan) y se añadieron criterios de pesos idénticos y diferencia anual, con tests de errores sembrados. El
   independiente ahora también vende antes de comprar y no compra sin liquidez (regla del plan).
2. Empalme de bonos: el cupón cero ignoraba el rodamiento por la curva (−0,3 pp/año a 2 años y −0,8 pp/año a
   5 años con curva positiva). Corregido: la historia larga sube 0,2-0,5 pp de CAGR (tabla 2) y los bonos de
   2016 pasan de +0,05 a +0,11 pp frente a la ficha. También se descartan meses sin dato a fin de mes y meses en
   que empieza un hueco de precios.
3. Rotación anual: no contaba la pata de liquidez y sí la compra inicial. La de tendencia pasa del 66 % al 118 %.
4. La tabla "desde el lanzamiento del último ETF" se llamaba "sin periodos empalmados", pero incluye meses
   rellenados con la referencia (se indica cuántos).
5. El test de no-lookahead de la estrategia de tendencia era vacío (los datos sintéticos no tenían tipos de
   interés y los pesos eran siempre `{}`). Se rehízo, junto con el de paridad de riesgo (todos los días, no uno
   de cada 20) y el de los estimadores del spread.

**Correcciones hechas al ejecutar por primera vez (antes de ver rentabilidades):**
1. Las estrategias del motor leían precios en cuarentena (días sin negociación); corregido.
2. "252 sesiones" se aplica como el último año natural (365 días) en las dos implementaciones, con volatilidad
   realizada (√Σr²). **Matiz de la auditoría:** la discrepancia se cerró llevando ambos cálculos a la misma
   lectura, sin decidir cuál de las dos era la del plan; la intención preregistrada (un año) se mantiene, pero
   es una aclaración hecha durante la ejecución.
3. Bucle infinito del motor en compras fraccionadas con liquidez justa; corregido con test.
4. Historia larga: "todo en liquidez" de la tendencia se confundía con "faltan datos"; corregido con test.

**Diferencias con las cifras publicadas.**
- Renta variable (ETF EUNL frente a MSCI World EUR neto): ±1,6 pp en años sueltos, sin umbral de aceptación
  preregistrado. Encaja con el desfase de fechas (Xetra no abre el 31 de diciembre y cierra antes que EE. UU.;
  las diferencias se compensan de un año al siguiente), pero **no está comprobado** con datos diarios del índice.
- Oro: solo 2025 (+1,7 pp). Contraste débil.
- Solo se comparan los años de los ETFs; los tramos reconstruidos (French, Bund cupón cero), en los que se
  apoyan las comprobaciones de crisis, no se contrastan con cifras oficiales.

**Para interpretar la tabla 4.**
- El 60/40 con costes supera al de la validación sin costes por la banda de rebalanceo del 5 % y por la
  liquidez remunerada con la regla de IBKR, no por los costes.
- En el caso del titular nada se vende, así que la cartera permanente y la tendencia **no son esas
  estrategias**: solo dirigen las aportaciones. Su TWR no es comparable.
- **Costes ×1 frente a ×2 en el caso del titular no es una sensibilidad a costes**: con una orden por aportación
  y títulos enteros, el coste cambia qué clase se compra y la trayectoria (tendencia: patrimonio final mayor con
  ×2 que con ×1). Para medir costes hacen falta fracciones o varias fechas de inicio.
- La columna "TIR neta de impuestos" coincide con la bruta en las filas sin IRPF.
- Ejecución: el motor espera a una sesión con precio válido y la orden caduca a las 5 sesiones (en la
  validación caducan 9-12 órdenes por estrategia, sobre todo de bonos en 2010-2016). La versión anterior de esta
  nota decía lo contrario.
- La política de dividendos "liquidez" sí cambia el TWR (la liquidez apartada no se invierte); compárense
  estrategias con la misma política.

**Límites de las comprobaciones de comportamiento:** tres de las ocho pasan casi por construcción (bonos >
renta variable en paridad de riesgo, 2022 con las dos patas en negativo, 60/40 frente a solo renta variable) y
ninguna detectaría un lookahead: son pruebas de sentido común, no de la implementación.

**Supuestos que siguen abiertos:** liquidez anterior a 1999 (tipo interbancario de Fráncfort, no invertible por
un particular); tipo de cambio anterior a 1999 como media mensual (aplana la volatilidad del oro y la renta
variable en EUR); series largas de investigación (French, AQR, Shiller) guardadas en su versión actual, **no
point-in-time**: la historia larga no sirve para elegir parámetros; empalmes antes de los ETFs; renta variable
de EE. UU. antes de 1990 como mundial (sesgo del mercado ganador); escala del IRPF de 2015 sin confirmar.
