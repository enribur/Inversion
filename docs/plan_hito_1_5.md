# Plan del hito 1.5: modelo de riesgo diario completo y backtest del VaR/ES (revisión 2; ejecutado, Fase 1 cerrada el 2026-12-03)

**Para qué sirve.** Es la puerta 2 de la Fase 1 (`docs/plan_fase1.md` §0). Es el modelo de riesgo diario de la cartera total y la base del Risk Engine, que en la Fase 2 vetará operaciones y reducirá riesgo **sin intervención del titular**.

**Principio (titular, 2026-12-03): el sistema actúa solo.**
- El titular fija los parámetros exteriores de `config/risk_limits.yaml`: caída máxima del −25 %, bandas por clase y liquidez mínima.
- Todo lo operativo se deriva de esos parámetros con reglas preregistradas y validadas: límites de ES, alertas, vetos y reducciones de riesgo. Ningún paso pide una decisión al titular.
- Si algo falla (datos o modelo), el sistema se protege solo (§6).

## 1. Fallos de la revisión 1

| # | Fallo | Arreglo |
|---|---|---|
| 1 | Previsiones desde 2010-10 con ventanas de 500 y 750 sesiones y datos desde 2009-11: es imposible. Además, cada modelo empezaría en una fecha distinta y las comparaciones no serían justas | Muestra común: todas las previsiones empiezan cuando todos los modelos tienen su ventana completa (≈ 2012-11). Unas 3.500 sesiones. Se declara |
| 2 | Unos 9 tests por modelo al 5 %: un modelo correcto fallaría alguno ≈ 1 de cada 3 veces | Corrección de Holm por modelo (5 % para el conjunto de sus tests) |
| 3 | Elegir por un orden fijo ignora la precisión | Comparación con una función de pérdida estrictamente consistente para el VaR y el ES juntos (FZ0 de Fissler-Ziegel, Patton et al. 2019), que premia acertar, no dar poco riesgo, y conjunto de confianza de modelos (MCS). El orden solo desempata |
| 4 | El límite de ES lo decidía el titular: contradice que el sistema actúe solo | Se deriva automáticamente del −25 % (§5) |
| 5 | Incompleto: sin descomposición del riesgo, sin horizontes largos, sin estrés, sin relación con la caída del −25 % y sin acciones | Añadido (§2-§6) |
| 6 | Solo un modelo paramétrico, y normal, que subestima las colas | Student-t, GARCH con asimetría y FHS filtrado con GARCH |
| 7 | Una sola cartera | También la cartera real del motor, cada instrumento y 8PSG desde 2020-04 (información) |

## 2. Qué mide el modelo (todo diario, punto en el tiempo: la previsión de t+1 usa solo cierres hasta t)

1. **Volatilidad de cada activo:**
   - EWMA (λ = 0,94 y 0,97).
   - GJR-GARCH(1,1) con asimetría. Se reestima cada mes solo con datos pasados, en una ventana de 2.000 sesiones o la que haya.
2. **Dependencia:**
   - Correlación EWMA.
   - Covarianza de Ledoit-Wolf con ventana corta (63) y larga (750).
   - Vigilancia del signo de la correlación entre bonos y acciones (cambio de régimen: en 2022 bonos y acciones cayeron juntos).
3. **Cola de la distribución:** normal; Student-t con grados de libertad estimados solo con el pasado; histórica filtrada (FHS), que conserva las colas reales.
4. **Medidas:**
   - VaR 95 %, 97,5 % y 99 %, y ES 97,5 % a un día.
   - VaR y ES a 10 días por simulación de trayectorias con FHS.
   - **Probabilidad de que la cartera supere el −25 % desde su máximo en los próximos 21 y 63 días**, dada la caída actual. Es el puente entre el modelo y el parámetro del titular.
5. **Descomposición del riesgo:** contribución de cada clase al ES (Euler: marginal y por componente). La necesitarán los límites por contribución (por ejemplo, el cripto en la Fase 8).
6. **Estrés:**
   - Repeticiones diarias de crisis con datos: 2011 (euro), 2013 (taper), 2015-08, 2016 (Brexit), 2018-T4, 2020-03 y 2022.
   - Choques hipotéticos: renta variable −20 % y −35 %; tipos +200 pb (bonos 3-7 años ≈ −10 %); oro −25 %; caída conjunta de bonos y acciones.
   - Estrés inverso: qué choque llevaría la cartera actual al −25 %.
   - Los escenarios de 1973-74, 2000-03 y 2007-09 siguen en el simulador mensual.
7. **Liquidez:** días para deshacer cada posición sin pasar del 20 % del volumen medio diario.

## 3. Modelos candidatos (parámetros fijados de antemano, de la literatura)

| Modelo | Volatilidad / dependencia | Cola |
|---|---|---|
| A. Histórico (control) | — (ventana de 500 sesiones) | Histórica |
| B. EWMA normal | EWMA 0,94 | Normal |
| C. EWMA t | EWMA 0,94 | Student-t |
| D. FHS-EWMA | EWMA 0,94 por activo; remuestreo conjunto de 500 sesiones | Histórica filtrada |
| E. FHS-GARCH | GJR-GARCH por activo; remuestreo conjunto | Histórica filtrada |
| F. Ledoit-Wolf con dos ventanas | La mayor varianza de las dos ventanas | Normal |
| G. Combinado | El mayor de E y C cada día (`docs/diseno.md` §6.2: «FHS + paramétrico») | — |

## 4. Validación y elección (preregistradas)

- **Cartera principal:** la mezcla moderada con la forma de invertir decidida (decisión 10; liquidez en XEON según la revisión 2 del 1.4), reequilibrada cada día.
- **Tests de cada modelo:**
  - Kupiec y Christoffersen (cobertura condicional) al 97,5 % y al 99 %.
  - Residuos del ES de McNeil-Frey con bootstrap.
  - Holm al 5 % sobre los cinco tests.
  - Información: Z2 de Acerbi-Székely, semáforo de Basilea por años, mitades, crisis, cada instrumento, cartera real del motor y 8PSG.
- **Elección:**
  - Entre los modelos que pasan, conjunto de confianza (MCS al 90 %) sobre la pérdida FZ0.
  - Dentro del conjunto, el primero en el orden E, D, G, C, B, F, A (robustez de las colas primero; el control al final).
- **Si ninguno pasa:** la puerta 2 no se supera y se declara. El sistema no puede pasar a la Fase 2 con ese modelo.
- **Calibración de la probabilidad de caída:** las probabilidades previstas frente a la frecuencia real de caídas de entre el 5 % y el 10 % (umbrales con suficientes casos en 2012-2026). Es información para el §5; el −25 % no se ha dado en el periodo.
- **Registro:** familia `fase1_riesgo` (`seleccion: true`) y `config/preregistro_1_5.yaml` en un commit anterior a la primera ejecución. Cada modelo cuenta como ensayo.

## 5. Límites operativos derivados del −25 % (automáticos)

- **Presupuesto de caída:** P = 25 % − caída actual desde el máximo (TWR).
- **Límite de ES:** el ES 97,5 % diario de la cartera no puede pasar de P / k. El factor k se fija con la regla preregistrada siguiente: el menor k tal que, en el simulador mensual del 1.3 (10.000 trayectorias, las condiciones del perfil) **y** en el motor diario de 2010 a 2026, aplicar el límite deja la probabilidad de superar el −25 % por debajo del 5 % (la `prob_maxima` del titular). k se calcula, no se elige mirando la rentabilidad.
- **Probabilidad de caída:** si la probabilidad prevista de superar el −25 % en 63 días pasa del 5 %, se activa la misma reducción.
- **Qué hace el sistema** (en la Fase 2; aquí se diseñan y se backtestean):
  - veta las compras que suban el ES por encima del límite;
  - si el límite se supera, reduce la renta variable y el oro hacia el mínimo de sus bandas en escalones, hasta volver dentro;
  - vuelve a entrar con reglas fijas cuando el ES baja del 80 % del límite durante 10 sesiones.
- **Validación de estas acciones:** cambian la rentabilidad, así que no se adoptan sin validación estadística (CLAUDE.md).
  - Backtest en el motor diario de 2010 a 2026 y en el simulador.
  - Se adoptan si reducen la probabilidad de superar el −25 % y no cuestan más que el umbral validado del 1.4 (0,53 % del patrimonio a 10 años).
  - Si cuestan más, el informe lo publica y el sistema usa solo los vetos de compra.
  - Familia propia: `fase1_limites`.

## 6. Protección automática ante fallos

- **Datos que faltan, precios congelados o saltos anómalos** (controles de Pandera): el modelo usa la última estimación válida, con la volatilidad aumentada un 50 %. Si faltan más de 5 sesiones, no se compra nada con riesgo y se alerta.
- **Modelo degradado:** el semáforo de Basilea en rojo en los últimos 250 días o el test de Kupiec rechazado en una ventana móvil de 500 sesiones. El Risk Engine pasa al modelo más prudente del conjunto (G) y lo registra. Volver atrás exige superar los tests de nuevo.
- **Cambios de modelo:** cualquier cambio de modelo o parámetro pasa por un preregistro y su validación. La reestimación mensual del GARCH es automática, pero sus reglas son fijas.

## 7. Código (con tests de casos a mano y de no-lookahead por variable)

- **`src/inversion/risk/`:**
  - `data.py`: rentabilidades diarias en EUR con dividendos, empalme del oro y controles.
  - `volatility.py`: EWMA y GJR-GARCH.
  - `dependence.py`: correlación EWMA y Ledoit-Wolf.
  - `models.py`: los modelos A a G.
  - `measures.py`: VaR, ES, horizonte de 10 días, probabilidad de caída y contribuciones.
  - `stress.py`: estrés histórico, hipotético e inverso.
  - `backtests.py`: Kupiec, Christoffersen, McNeil-Frey, Acerbi-Székely, FZ0, MCS y Holm.
  - `limits.py`: presupuesto de caída, límite de ES y acciones.
- **Tests:**
  - valores conocidos de la chi cuadrado y de la literatura;
  - EWMA a mano;
  - Ledoit-Wolf frente a scikit-learn;
  - el FHS con volatilidad constante reproduce el histórico;
  - en cada variable, cambiar los datos posteriores a t no cambia la previsión de t.
- **Dependencias:** probablemente `arch` (GARCH) y `scipy`. Se añaden con uv y se declaran.
- **Scripts:** `scripts/riesgo_fase1.py` (validación y elección) y `scripts/limites_fase1.py` (k y acciones). Escriben `docs/calidad/<fecha>_riesgo.md` y `_limites.md`.

## 8. Riesgos y sesgos

| Riesgo | Cómo se trata |
|---|---|
| Ajustar el modelo a los datos del test | Parámetros fijos o estimados solo con el pasado; reglas preregistradas; mitades como información |
| Muchos modelos y tests | Holm por modelo, MCS y orden fijo; todo se publica y se registra |
| Colas reales más gordas que las del modelo | FHS, Student-t, ES, estrés y límites exteriores independientes del modelo |
| Pocas excepciones al 99 % (≈ 35 esperadas) | Se declara la potencia; el 97,5 % da ≈ 88 |
| Desde 2012 no hay ninguna caída del −25 % para validar la probabilidad de caída | Se calibra con caídas menores y con el simulador del 1.3, que incluye 1973-74, 2000-03 y 2007-09; se declara |
| Las reducciones de riesgo venden tarde y compran tarde (coste) | Se validan con coste real y solo se adoptan si no cuestan más que el umbral |
| Complejidad (más código, más fallos) | Cada pieza con tests; el modelo más sencillo que pase sigue en el informe como control |

## 9. Hitos internos

- **1.5a:** datos, modelos, backtest y elección (puerta 2).
- **1.5b:** límites derivados del −25 % y backtest de las acciones (`fase1_limites`).
- El 1.6 recoge las dos en el informe de la puerta.

## 10. Lo que necesito

Solo la aprobación del plan. No hay ninguna decisión operativa para ti: los límites se derivan de tus parámetros.

## Resultado del 1.5a (2026-12-03)

Informe: `docs/calidad/2026-12-03_riesgo.md` (15 ensayos en `fase1_riesgo`: 7 candidatos, λ 0,97 y 7 de la
sensibilidad de la cuarentena).

- **Modelo elegido: E (FHS-GJR-GARCH).** Es el único que pasa los cinco tests con Holm (excepciones 86/81 al
  97,5 % y 38/32 al 99 %; McNeil-Frey p = 0,47) y pasa en las dos mitades. El G (combinado) solo cae por
  agrupamiento de excepciones al 97,5 %; D, C, B, F y A no pasan.
- Robusto a la sensibilidad de la cuarentena (con los cierres de volumen 0, el elegido sigue siendo E).
- **Puntos débiles para el 1.5b:** a 10 sesiones el FHS con volatilidad constante subestima la cola (9
  excepciones al 99 % frente a 3,2 esperadas, p = 0,008), y la probabilidad de caída del 5-10 % sale algo
  por debajo de la real (p. ej. 1,7 % prevista frente a 2,6 % real para −10 % en 63 sesiones). Los límites
  del 1.5b no pueden apoyarse en esas medidas sin corregirlas con una regla validada.
- Declarado: la muestra común empieza en 2014-02 (no 2012-11) por el calentamiento del GARCH; el GJR-GARCH
  no converge en 23 reestimaciones de los bonos y 121 del monetario (se mantienen los parámetros previos);
  la cartera real del motor pasa al 1.5b.

### Repaso de fallos del 1.5a (2026-12-03)

Revisados lookahead (volatilidades, GARCH, t, ventanas FHS y Ledoit-Wolf: solo filas anteriores al día
previsto), fórmulas (ES de la t, FZ0, Kupiec, Christoffersen, Holm, MCS) y datos. Ninguno cambia el resultado:

1. **GARCH de bonos y monetario casi degenerado** (persistencia en la frontera de 1, varianza casi constante):
   efecto de la cuarentena de SXRP y de la volatilidad ínfima de XEON. Los ajustes no estacionarios se
   rechazan y se mantiene el último válido; no hay explosión de varianza. Declarado.
2. **McNeil-Frey sin estandarizar**: es lo preregistrado (pérdida − ES), pero el test original estandariza
   por la volatilidad. Comprobado como información: con residuos estandarizados por el ES previsto, E sigue
   pasando (p = 0,245; D 0,350; G 0,326; A pasa a 0,032, pero ya no pasaba). Los preregistros futuros
   usarán la versión estandarizada.
3. **Etiqueta del «último día»**: la probabilidad de caída y las contribuciones del §4-§5 del informe usan
   la previsión para el 30-11-2026, hecha con los cierres hasta el 27-11, no la de la sesión siguiente. Para
   el sistema en vivo hace falta la previsión del día siguiente al último cierre: se añade en el 1.5b.
4. **Divisa de las distribuciones** no se comprobaba (todas son en EUR): ahora se exige, con test.

## Revisión 3 del 1.5b (2026-12-03, aprobada por el titular el mismo día)

El repaso del 1.5a encontró cuatro fallos en el §5 aprobado. Ninguno se puede arreglar sin cambiar el plan:

| # | Fallo del §5 | Por qué importa |
|---|---|---|
| 1 | «El menor k tal que la probabilidad de superar el −25 % quede por debajo del 5 %» | El moderado ya da 1,9 % **sin límites** (1.4): el menor k cumple siempre y el límite no actuaría nunca. La regla es degenerada |
| 2 | Medir esa probabilidad «en el motor diario de 2010 a 2026» | Es una sola trayectoria y su peor caída es del −12,9 %: no da una probabilidad |
| 3 | Aplicar un límite de ES diario en el simulador mensual | El simulador no tiene rentabilidades diarias: hace falta una aproximación declarada |
| 4 | «Reducir renta variable y oro hacia el mínimo de sus bandas» | La renta variable del moderado (30 %) **ya está en su mínimo** (`risk_limits.yaml`): solo se puede reducir el oro (15 % → 0 %, como mucho 10 puntos al mes) |

**Cambios propuestos:**

1. **Regla condicional en lugar de k global.** En cada sesión, la probabilidad prevista de llegar al −25 % desde el
   máximo en las próximas 63 sesiones, dada la caída actual, no puede pasar del 5 % (`prob_maxima` aplicada en
   cada momento, no solo de media). El límite de ES es su equivalente: ES* (caída actual) = el ES 97,5 % diario
   con el que esa probabilidad vale justo el 5 %, calculado por simulación FHS con el modelo E. Así k = P / ES*
   sale del modelo para cada nivel de caída y no se elige mirando la rentabilidad.
2. **Corrección de la subestimación a varios días** (hallazgo del 1.5a): la volatilidad de las trayectorias se
   multiplica por el menor factor c ∈ {1,00; 1,05; …; 2,00} con el que la probabilidad prevista de caídas del
   5 % en 63 sesiones no queda por debajo de la frecuencia real, calculado solo con arranques ya resueltos (punto
   en el tiempo, mínimo 36; antes, c = 1,25 declarado).
3. **Acciones dentro de las bandas del titular:**
   - Vetar compras de renta variable, España y oro que suban el ES por encima del límite; esas aportaciones van a
     XEON y bonos.
   - Si el límite se supera, bajar el oro en escalones hacia el 0 %, respetando el cambio máximo de 10 puntos al mes.
   - La renta variable no baja de su mínimo del 30 %: si aun así se supera el límite, el sistema alerta y lo
     publica. Bajar ese mínimo es decisión del titular, no del sistema.
   - Reentrada fija: cuando el ES lleva 10 sesiones por debajo del 80 % del límite.
4. **Validación:**
   - Motor diario 2010-2026 con costes reales: cuánto cuesta (rentabilidad y patrimonio final) y cuántas veces actúa.
   - Simulador mensual del 1.3 (10.000 trayectorias, con 1973-74, 2000-03 y 2007-09): la volatilidad diaria se
     aproxima con una EWMA de las rentabilidades mensuales de la trayectoria dividida por √21 (declarado). Mide la
     probabilidad de superar el −25 % con y sin acciones y el coste mediano.
   - Adopción como en el §5: si reducen esa probabilidad y no cuestan más del 0,53 % del patrimonio a 10 años. Si
     cuestan más, solo vetos de compra.
   - Familia `fase1_limites`; preregistro `config/preregistro_1_5b.yaml` antes de la primera ejecución.
5. **Lo que faltaba del plan:**
   - Protección ante fallos del §6: datos congelados o ausentes → última estimación con volatilidad × 1,5, y más de
     5 sesiones sin datos → sin compras con riesgo; modelo degradado (Basilea en rojo en 250 sesiones o Kupiec
     rechazado en 500) → pasa al G.
   - Previsión del día siguiente al último cierre (la que usa el sistema en vivo).
   - Vigilancia del signo de la correlación entre bonos y acciones en el informe.
   - Las siete crisis históricas del §2.6 como información.

**Expectativa honesta:** hoy el límite estaría lejos (ES 1,9 % frente a un ES* de en torno al 3 % sin caída). Solo
actuaría en caídas profundas o con volatilidad muy alta, como en marzo de 2020, que es justo cuando vender sale
más caro. El backtest dirá si compensa; si no compensa, solo quedan los vetos.

## Revisión 4 del 1.5b (2026-12-03, aprobada por el titular el mismo día; renta variable mínima en emergencia: 0 %)

Antes de la ejecución que cuenta, una prueba de humo sin registro (mismo código y preregistro) y tres diagnósticos
con la historia mensual 1972-2026 (`scripts/diagnosticos/`) muestran que la revisión 3 es mala. **No se ejecuta.**

**Fallos de la revisión 3:**

1. **La palanca es perversa.**
   - En el 5 % de meses peores de la renta variable, el oro sube de media un +1,0 % y los bonos un +0,9 %.
   - La peor caída histórica en 36 meses del moderado es del 11,6 %. Con el oro pasado a monetario sube al 14,2 %.
   - Vender oro cuando sube el riesgo deja la cartera menos preparada para una crisis real.
2. **Dentro de las bandas no hay palanca útil.** El moderado ya es casi la mezcla más resistente de su banda. La mejor
   alternativa gana 0,8 puntos y la óptima de 2000-2026 empeora fuera de muestra (del 8,7 % al 12,5 % en 1972-1999).
3. **El horizonte no encaja.** La regla a 63 sesiones solo actuó en marzo de 2020, un crac rápido que se recuperó solo.
   En el motor vendió oro en la caída y lo recompró después: −414 € y una caída máxima de −12,7 % frente a −12,2 %.
4. **La adopción no es una validación estadística.** Con la regla preregistrada se habría adoptado la reducción del oro:
   la peor probabilidad bajaba de 1,89 % a 1,81 % (0,08 puntos, sin test) mientras el escenario sintético empeoraba.
5. **La protección de «modelo degradado» da falsas alarmas.** Un test al 5 % repetido cada día sobre ventanas solapadas
   la activó en 531 sesiones (el 16 %), también hoy, aunque el modelo pasa sus tests.
6. **El simulador decidía con otra regla:** la volatilidad venía de una aproximación mensual y de la tabla de hoy.
7. **Cada venta realiza plusvalías y paga IRPF.**

**Propuesta: regla de supervivencia sin modelo (al estilo de Grossman y Zhou, 1993).**

- **Regla:**
  - Cada sesión, la peor caída que sufriría la cartera actual en cualquier ventana histórica de 36 meses (S, con la
    historia hasta ese día) tiene que caber en el colchón que queda: 1 − 0,75 / (1 − caída actual).
  - No usa el modelo de volatilidad, el horizonte coincide con el de las caídas reales y es la misma regla en el
    motor y en el simulador.
- **Escalera resultante** (renta variable máxima que aguanta la peor crisis 1972-2026, resto en las proporciones del
  moderado):
  - hasta una caída del 15 %, el 30 % actual;
  - con un 18 %, el 20 %;
  - desde el 20 %, ninguna: el resto también pasa a liquidez.
  - La regla vuelve sola cuando la caída se recupera, sin parámetros de reentrada.
- **No vende diversificadores primero.** Baja la renta variable, que es lo que manda en las crisis. Por debajo del
  30 % hace falta un parámetro del titular: «renta variable mínima en emergencia».
- **El modelo de riesgo del 1.5a pasa a vigilancia:**
  - ES diario, alertas, probabilidad de caída y la correlación bonos-acciones;
  - el estrés de «fallo de la diversificación» como alerta;
  - el tamaño de las posiciones en la Fase 2.
  - Modelo degradado: solo el semáforo de Basilea, un test diseñado para vigilancia continua.
- **Adopción con validación:**
  - test de McNemar emparejado sobre las trayectorias que superan el −25 % con y sin la regla (5 %);
  - coste ≤ 0,53 %;
  - no empeorar ninguna crisis real ni el sintético;
  - validación cruzada: S calculada con 1972-1999, evaluada en trayectorias de 2000-2026, y al revés.
- **Sesgo declarado:** S sale de la misma historia que alimenta el simulador. Por eso la validación cruzada entre
  mitades es obligatoria.

## Resultado del 1.5b (2026-12-03): se adopta la regla de supervivencia

Ejecución que cuenta con el preregistro versión 3 (commit 69ec890), 4 ensayos en `fase1_limites`. Informe:
`docs/calidad/2026-12-03_limites_v3.md`. Cumple las cinco condiciones preregistradas:

- **Peor probabilidad de superar el −25 %:** 1,89 % → 0,06 %.
- **McNemar:** 132 trayectorias salvadas frente a 1 perdida (p < 0,0001).
- **Validación cruzada:** mejora en las cuatro combinaciones de mitad y bloque.
- **Coste:** 0,06 % del patrimonio mediano.
- **Crisis:** ninguna crisis real empeora; el sintético pasa del −26,2 % al −21,4 %.

**Versión 3 del preregistro.** La prueba de humo de la versión 2 (sin registro) destapó que los escalones de
liquidez eran inalcanzables con el tope de 10 puntos por clase y mes. La escalera pasó a octavos antes de la
ejecución que cuenta, y el código rechaza ahora cualquier escalera con un salto mayor que el tope. Se declara: la
corrección se hizo después de ver la prueba, pero responde a un fallo de diseño contra lo aprobado («el resto
también pasa a liquidez»), no a los resultados. La versión 2 también adoptaba la regla.

**Límites que se declaran:**

- La regla solo actúa con caídas mayores del 15 %. En el motor diario 2010-2026 no actuó nunca: la peor caída
  fue del 12,6 %.
- Su valor está en las colas que la historia de ETFs no contiene: el sintético y las trayectorias simuladas.
- La tabla S sale de la historia, y la «diversificación fallida» (bonos y oro cayendo con la bolsa) daría una S
  del 33,4 %. La regla solo conoce el pasado: por eso la correlación bonos-acciones queda en vigilancia.

### Versión 4 del preregistro (2026-12-03): topes por clase

El test de coherencia del 1.6 (`tests/unit/test_sistema_fase1.py`) encontró dos incoherencias de la regla
adoptada con `config/risk_limits.yaml`:

1. **Liquidez por encima del 70 %** en los escalones 11-14. El titular autorizó una liquidez máxima de emergencia
   del 100 % (`emergency_max_liquidity`). No cambia la regla.
2. **Oro hasta el 21 %** en los escalones 1-8, cuando la banda del titular es 0-15 %. La escalera respeta ahora el
   tope de cada clase y reparte lo sobrante entre las demás. Esto cambia la regla, así que la versión 4 se
   revalida con otra ejecución que cuenta. Los 4 ensayos de la versión 3 siguen registrados y cuentan.

Fallo del proceso: la versión 3 se ejecutó sin comprobar la escalera contra las bandas. La comprobación queda
ahora como test permanente.

**Resultado de la versión 4 (ejecución que cuenta, commit 63464d0; 6 ensayos en `fase1_limites`):** se adopta.
Informe en `docs/calidad/2026-12-03_limites_v4.md`.

- **Peor probabilidad de superar el −25 %:** 1,89 % → 0,02 %.
- **McNemar:** 132 trayectorias salvadas y ninguna perdida.
- **Validación cruzada:** la peor mitad pasa del 3,00 % al 0,01 %.
- **Coste:** 0,08 %.
- **Sintético:** del −26,2 % al −21,7 %.

**La regla vigente es la versión 4.** El caso «sin regla» difiere en décimas de la versión 3 porque entre ambas
entró la ingesta diaria de tipos (12:30 UTC), y el sistema point-in-time la usa.
