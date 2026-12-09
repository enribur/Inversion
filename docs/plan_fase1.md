# Plan de la Fase 1 — Asignación de activos (revisión 4, APROBADO)

**Estado:** aprobado por el titular el 2026-12-02 (revisión 4). La Fase 0 está cerrada.

**Referencias:**
- `docs/diseno.md`: §7 (validación), §12 (puerta), §15.1 (objetivo y pérdida máxima del −25 %) y §18 (capa de asignación).
- `config/risk_limits.yaml`: límites exteriores provisionales del perfil moderado.
- `docs/calidad/2026-12-02_auditoria.md`.

**Cambios:** al final del documento, en "Qué cambió y por qué" (revisiones 4, 3 y 2).

## 0. Objetivo y puerta

**Objetivo:** decidir qué parte del patrimonio va a cada clase de activo (asignación estratégica, escalón D0). El método tiene que ser defendible fuera de muestra y respetar la pérdida máxima del −25 %. Además, hace falta un modelo de riesgo de la cartera total que sirva de base al Risk Engine.

**Puerta de salida** (§12):
1. **Asignación estratégica:**
   - Se elige con el criterio de §3, fijado antes de ver resultados.
   - Si una mezcla simple la iguala dentro del margen del azar, se adopta la simple.
   - Las dos salidas son válidas.
2. **Modelo de riesgo:** validado con un backtest del VaR/ES (Kupiec y Christoffersen) sobre datos diarios de 2010 a 2026.
3. **Registro:**
   - Todo ensayo pasa por el registro obligatorio del hito 0.9 (MLflow más el registro que solo admite altas).
   - La familia `fase1_asignacion` se declara en `config/familias.yaml` en un commit anterior al primer ensayo. Los tres perfiles eligen de la misma rejilla, así que comparten familia y contador.
   - Se publican el Deflated Sharpe y la PBO, con N bruto y efectivo. En esta fase informan; no deciden (decide la regla de §3).

**Escalón D1 (señales tácticas):** sale de esta fase. Motivo en §5.

## 1. Universo

| Clase | Datos (Fase 0) | Instrumento | Entra |
|---|---|---|---|
| Renta variable global | Empalme desde 1972 | EUNL (acumulación) | Sí |
| Renta variable España | IBEX en datos | ETF del IBEX | Según la decisión 3 |
| Bonos de gobierno euro 3-7 años | Empalme desde 1972 (con el rodamiento ya corregido) | SXRP | Sí |
| Oro | **Desde 1979-12** (ver §2.2) | 4GLD | Sí, con su sesgo declarado |
| Liquidez | Fráncfort → EONIA → €STR | Monetario en EUR o Letras | Sí (mínimo del 5 %) |
| Tendencia | AQR (backtest de investigación) | Ninguno UCITS en los datos | No (decisión 5) |
| Bonos ligados a la inflación | Sin datos | — | No, hasta tener datos fiables |

## 2. Cómo se elige la asignación estratégica

### 2.1 Separar riesgo y rentabilidad

La revisión 1 sacaba del histórico tanto el riesgo como la rentabilidad. Eso sesga de forma grave en favor de los bonos: sus rentabilidades de 1980 a 2020 vienen de 40 años de tipos que bajaban desde el 10-15 %. Hoy el tipo de partida está en torno al 2-3 %, así que esa rentabilidad no puede repetirse. Un optimizador alimentado con medias históricas elige lo que mejor fue en la muestra, que es exactamente el sobreajuste que el proyecto quiere evitar.

Propuesta:
- **Riesgo, del histórico:** volatilidades, correlaciones, colas y caídas. Las trayectorias se generan con bootstrap por bloques de 12-24 meses sobre rentabilidades **desmediadas**.
- **Rentabilidad esperada, de supuestos declarados y prudentes:**
  - Bonos: su rentabilidad a vencimiento actual.
  - Liquidez: el €STR actual.
  - Renta variable: liquidez más una prima prudente, con sensibilidad a la baja.
  - Oro: igual a la liquidez, sin prima.
- **Cálculo con el IRPF y los costes reales** de tu caso (§4).

Con rentabilidades esperadas prudentes, el problema queda casi reducido a una sola pregunta: **cuánto riesgo cabe dentro del −25 %**. Es transparente y apenas tiene parámetros que sobreajustar.

### 2.2 Sesgos de los datos que hay que tratar

- **El oro empieza en diciembre de 1979, justo en su máximo histórico.** Hasta 2001 perdió en torno al 60 % en términos reales. Su muestra está sesgada a la baja y le falta la década de 1970, cuando fue la mejor cobertura frente a la inflación.
  - Propuesta: buscar una serie fiable desde 1971 (fixing de Londres).
  - Si no aparece, el peso del oro no sale de la optimización: se fija por regla dentro de su banda (decisión 4).
- **La historia larga no es point-in-time** (series de investigación revisadas). Para el riesgo de una asignación a 10 años el efecto es pequeño, pero se declara.
- **Antes de 1999 el tipo de cambio es una media mensual,** y eso aplana la volatilidad en EUR. Las caídas se miden también con 1999-2026 solo y manda la peor de las dos mediciones.
- **El bootstrap no genera crisis peores que las de la muestra.** Por eso, además del bootstrap, se exigen escenarios de estrés deterministas:
  - 1973-1974 (inflación);
  - 2000-2003;
  - 2008;
  - 2022 (bonos y acciones caen a la vez);
  - un escenario de acciones −55 % con bonos −15 %.

### 2.3 Criterio de elección (preregistrado)

**Candidatas:**
- Una rejilla de 5 pp dentro de los límites de `config/risk_limits.yaml`.
- Cada punto de la rejilla cuenta como un ensayo.

**Restricciones (las dos, decisión 2):**
- **(a)** En los escenarios de estrés la caída no supera el −25 %.
- **(b)** En el bootstrap, la probabilidad de caer más del 25 % en 10 años es ≤ 5 %.

**Elección:** entre las candidatas que cumplen ambas, la de mayor crecimiento mediano neto de costes e impuestos.

**Lo que esto implica (para no engañarnos):**
- Con rentabilidades esperadas declaradas, más renta variable siempre da más crecimiento esperado, mientras la prima sea positiva. La elección será casi siempre **la mezcla con más riesgo que cabe en las restricciones**. Eso es lo que se busca: la pregunta real es cuánto riesgo cabe.
- **Sensibilidad preregistrada:** con primas del 2 %, el 3,5 % y el 5 %, la elección no debería moverse más de un punto de la rejilla. Si se mueve más, se declara y se elige la de la prima más baja.

**Cómo se simula cada candidata** (si no, el riesgo sale subestimado):
- **Con tu política real:** aportación mensual, una orden por aportación al ETF más alejado de su peso y sin ventas. Los pesos derivan con el mercado, y la caída se mide sobre la cartera que de verdad tendrías, no sobre una rebalanceada cada mes.
- **Reequilibrio con venta (revisión 4):** si la renta variable supera su objetivo en más de 7,5 pp, se vende lo justo para volver al objetivo, pagando el IRPF que toque en la simulación. El diagnóstico previo (familia `fase1_diagnostico`) mostró que, sin ventas, un 60/40 llegó a tener un 69 % de renta variable a 10 años y un 72 % a 20: las aportaciones dejan de bastar cuando el patrimonio crece. El techo de la renta variable se vigila sobre el **peso real**, no sobre el objetivo.
- **España no se optimiza:** la fija el titular (§2.7). Se simula con el 10 % de la renta variable, con sensibilidad al 0 % y al 15 %.
- **El oro, al 10 % fijo** si no aparecen datos desde 1971 (decisión 4).

**Alternativas de control** (también preregistradas):
- 40/60 (renta variable / bonos);
- 50/40/10 (renta variable / bonos / oro);
- paridad de riesgo;
- cartera permanente;
- un fondo multiactivo con rebalanceo interno, como alternativa de referencia (ver §4).

### 2.4 Aviso que cambia el punto de partida

Con nuestros datos, el 60/40 cayó un **−36 %** en la historia larga (mínimo en 1974) y un −28 % en 2008. Es decir, **un 60 % de renta variable ya incumple el −25 %**. Lo más probable es que el resultado quede en torno a un 35-45 % de renta variable. Conviene que lo sepas antes de empezar: el perfil moderado del −25 % implica bastante menos bolsa de la que se suele asociar a "moderado".

### 2.5 Tres perfiles de riesgo

Petición del titular (2026-12-02). La Fase 1 calcula la asignación de los tres perfiles con el mismo método
(§2.3), cada uno con su límite de caída. Los tres se preregistran juntos y sus ensayos cuentan para el Deflated
Sharpe. Tú eliges perfil viendo los resultados de los tres, y se puede cambiar después con las reglas de §15.1.1.

**Pesos orientativos.** Se han calculado a partir de cifras que ya están publicadas:
- La renta variable sola cayó entre un −49 % y un −53 % en 2000-2003 y en 2008.
- El 60/40 cayó un −36 % en la historia larga.

**No son el resultado de una optimización.** Para no contaminar la prueba fuera de muestra, no se ha calculado ninguna mezcla nueva con los datos: son el punto de partida y una alternativa de control más.

| | Prudente | Moderado | Dinámico |
|---|---|---|---|
| **Caída máxima tolerada** | −15 % | −25 % | −35 % |
| Renta variable | 25 % | 40 % | 60 % |
| · de ella, España (objetivo 10 % de la renta variable, banda 0-15 %) | 2,5 % | 4 % | 6 % |
| Bonos de gobierno euro | 50 % | 40 % | 25 % |
| Oro | 10 % | 10 % | 10 % |
| Liquidez (mínimo 5 %) | 15 % | 10 % | 5 % |
| **Límites exteriores de la renta variable** | 15-35 % | 30-50 % | 45-70 % |
| Para quién | Puede necesitar el dinero en 1-3 años o le quitaría el sueño ver −20 % | Horizonte de 5 años o más; aguanta un año malo sin vender | Horizonte de 10 años o más; aguanta ver la cartera un tercio abajo sin vender |
| Crecimiento esperado | El menor | Intermedio | El mayor, con caídas largas (2000-2003 tardó años en recuperarse) |

**Notas:**
- **Moderado:** el techo pasa del 60 % al 50 %, porque el 60/40 ya incumplió el −25 % (§2.4). Hay que cambiar `config/risk_limits.yaml`, y ese cambio solo lo hace el titular.
- **El oro se mantiene en el 10 % en los tres perfiles,** como peso por regla, hasta tener datos desde 1971 (decisión 4).
- **El dinámico casi no tiene margen:** en una crisis como 1973-1974 o 2008, el 60 % de renta variable rozaría el −35 %.
- **Ningún perfil garantiza su límite.** Las caídas pueden ser más rápidas que los rebalanceos, y con 250 € al mes solo se rebalancea con las aportaciones.

### 2.6 Rentabilidad esperada de los tres perfiles (ESTIMACIÓN, no hecho)

**Datos de la base (hechos, 2026-12-01):** €STR 2,44 %; tipos de la curva euro: 3,21 % a 2 años y 3,46 % a 5 años.

**Supuestos declarados:**

| Clase | Supuesto | Rentabilidad compuesta anual |
|---|---|---|
| Bonos 3-7 años | Su tipo actual | ≈ 3,4 % |
| Liquidez (monetario) | €STR − 0,1 | ≈ 2,3 % |
| Oro | Igual a la liquidez, sin prima | ≈ 2,4 % |
| Renta variable, escenario prudente | Liquidez + 2 % | 4,4 % |
| Renta variable, escenario central | Liquidez + 3,5 % | 5,9 % |
| Renta variable, escenario favorable | Liquidez + 5 % | 7,4 % |

Las primas de la renta variable son una predicción y son inciertas.

**Rentabilidad nominal compuesta anual de cada perfil,** antes de comisiones e IRPF:

| Perfil | Prudente (escenario) | Central | Favorable | Real central (inflación 2 %) |
|---|---|---|---|---|
| Prudente (25/50/10/15) | 3,4 % | 3,8 % | 4,2 % | ≈ 1,8 % |
| Moderado (40/40/10/10) | 3,6 % | 4,2 % | 4,8 % | ≈ 2,2 % |
| Dinámico (60/25/10/5) | 3,9 % | 4,8 % | 5,7 % | ≈ 2,8 % |

**Proyección a 10 años** con 100 € iniciales y 250 €/mes (30.100 € aportados), escenario central, con unos 0,2 pp/año de costes:

| Perfil | Patrimonio a 10 años |
|---|---|
| Prudente | ≈ 36.000 € |
| Moderado | ≈ 37.000 € |
| Dinámico | ≈ 38.000 € |

Entre perfiles la diferencia es de unos 2.000 €: con aportaciones, lo que más pesa es lo que se aporta. El IRPF se difiere hasta la venta, porque los ETFs son de acumulación.

Son cifras orientativas. La Fase 1 las sustituye por la distribución completa que dé la simulación (mediana y percentiles).

### 2.7 Peso de España (decisión del titular, 2026-12-02)

El titular fija el peso de España según la recomendación del sistema, que debe basarse en criterios objetivos.

**Regla preregistrada de la recomendación.** Se revisa cada trimestre y combina:
1. **Peso de España en el índice mundial** (alrededor del 1 % según `docs/diseno.md` §14; se actualiza con el dato de cada trimestre).
2. **Concentración del IBEX** por valor y por sector, frente al límite del 35 % por sector dentro de España.
3. **Diferencia de costes y fiscalidad** entre el ETF del IBEX (de distribución: tributa cada año) y la renta variable global (de acumulación).
4. **Contribución al riesgo de la cartera** (caída en los escenarios de estrés con y sin España).

**Lo que la regla no hace:** variar el peso según si "España está barata o cara". Eso es una señal táctica y necesita superar las puertas de §7.5 antes de influir en la recomendación.

## 3. Fuera de muestra

Con las rentabilidades declaradas (§2.1), lo que se elige con la historia es el **riesgo**. Así que lo que hay que comprobar fuera de muestra es que **el límite de caída se cumple**, no que la mezcla gane más.

- **Mitades cruzadas para el riesgo:** se elige con el riesgo de 1980-2002 y se comprueba la caída de esa mezcla en 2003-2026, y al revés. Las dos mitades son regímenes muy distintos: tipos que bajan desde el 15 % frente a tipos cercanos a cero, y bonos que protegen frente a 2022, cuando no protegieron. Si la mezcla elegida con una mitad incumple su límite en la otra, se toma la más prudente de las dos.
- **Estabilidad:** las dos mitades no deberían elegir mezclas que se diferencien en más de 10 pp de renta variable. Si se diferencian más, se declara que la historia no basta para afinar y se elige la más prudente.
- **Sin reserva intacta (corrección de la revisión 2):** la revisión 2 reservaba los últimos 3 años, pero ya se vieron en el informe 0.8. No hay datos sin mirar. **La prueba fuera de muestra de verdad será el paper trading** de las fases siguientes, y se declara así.
- **Regla de decisión frente a las alternativas simples:** la estratégica se adopta solo si gana a la mejor alternativa simple que cumple el mismo límite, por más margen del que da el azar (bootstrap de la diferencia), sin una probabilidad de caída peor. **Expectativa previa:** el informe 0.8 dio una PBO de 0,43 entre las estrategias de referencia. Lo más probable es que gane una mezcla simple, y eso es un resultado válido.

## 4. Tu caso: 100 € iniciales y 250 € al mes

Esto pesa más que cualquier optimización:
- **Comisiones:** con la tarifa fija de IBKR, cada orden cuesta como mínimo 3 €. Sobre una compra de 250 € es un **1,2 %**; con la escalonada (1,25 €, sin verificar), un 0,5 %. La diferencia entre dos asignaciones razonables rara vez llega a 0,5 pp al año.
- **Propuestas:**
  - **Una sola orden por aportación**, al ETF más alejado de su peso objetivo. Así ya funciona la política de aportaciones del motor.
  - **Comparar la frecuencia de compra:** mensual, bimestral o trimestral. Con compras trimestrales de 750 €, el coste baja al 0,4 % con la tarifa fija.
  - **Pocos instrumentos:** comparar 2, 3 y 4 ETFs.
  - **Rebalancear solo con aportaciones,** sin vender: vender genera IRPF.
- **Alternativa que hay que poner sobre la mesa (decisión 6):** los **fondos indexados traspasables**.
  - En España, traspasar de un fondo a otro no tributa, y en un fondo multiactivo el rebalanceo interno tampoco.
  - Muchas plataformas españolas no cobran comisión por compra y admiten importes fraccionados.
  - Con tu capital, la diferencia de costes y la de impuestos al rebalancear pueden ser mayores que todo lo que aporta la optimización.
  - Choca con la decisión de diseño "IBKR solo con ETFs", así que la decides tú. Como mínimo, propongo incluirla en la simulación como alternativa de control.

## 5. Por qué el escalón D1 sale de la Fase 1

- **Con 250 € al mes y sin ventas, una inclinación táctica de ±10 pp tarda meses en materializarse** y su efecto se pierde entre las comisiones.
- **Las señales candidatas ya se miraron en la Fase 0.** El momentum a 12 meses es la estrategia de tendencia de referencia. Volver a probarlas con los mismos datos sería espionaje de datos (*data snooping*).
- **Propuesta:** solo D0 en esta fase. D1 se replantea cuando el patrimonio haga viable rebalancear y haya datos fuera de muestra nuevos (paper trading).

## 6. Modelo de riesgo multiactivo

- **Volatilidades y correlaciones:** con contracción (*shrinkage*) y dos ventanas, larga y corta, para recoger que la correlación entre bonos y acciones cambia de signo.
- **ES:** histórico y por simulación, más los escenarios de §2.2.
- **Validación:** backtest diario del VaR de 2010 a 2026. Con datos mensuales hay muy pocas excepciones y el test no tiene potencia.
- **Uso:** es la base del Risk Engine de la Fase 2.

## 7. Hitos

| Hito | Contenido |
|---|---|
| 1.1 | Datos: oro desde 1971 si hay una fuente fiable; IBEX empalmado si entra España; comprobación de las clases |
| 1.2 | Simulador mensual: bootstrap desmediado por bloques con rentabilidades declaradas, tu política de aportaciones sin ventas, costes e IRPF. Registra cada ensayo con el `tracker` del hito 0.9. Validado frente al motor diario en el periodo con ETFs (misma política, diferencia de CAGR < 0,25 pp y de caída máxima < 2 pp: la diferencia mensual frente a diaria es esperable y se fija antes de ejecutar) |
| 1.3 | Preregistro (commit antes de ejecutar): rejilla, restricciones, primas, alternativas, regla de decisión y familia en `config/familias.yaml`. Ejecución con mitades cruzadas |
| 1.4 | Tu caso: frecuencia de compra, número de ETFs, ETFs frente a fondos (si se aprueba) |
| 1.5 | Modelo de riesgo y backtest del VaR/ES |
| 1.6 | Informe y revisión de la puerta |

## 8. Decisiones del titular

**Fase 1 cerrada (2026-12-03)** por el titular, con las desviaciones declaradas en `docs/calidad/2026-12-03_puerta_fase1.md`. La D1 queda fuera de la fase (§5).

0. **Cierre de la Fase 0 — decidido (2026-12-02):** hito 0.9 hecho y Fase 0 cerrada.
1. **Límites exteriores — decidido (2026-12-02):** renta variable del moderado al 30-50 % en `config/risk_limits.yaml`.
   - **Propuesta:** los de los tres perfiles de §2.5. En el moderado, la renta variable pasa del 30-60 % actual al 30-50 %.
   - El resto se queda como en `config/risk_limits.yaml`: bonos 0-60 %, oro 0-15 %, liquidez 5-70 %.
   - La revisión 1 proponía un 20-90 %, que contradecía ese fichero y el perfil moderado de §15.1.1.
   - El fichero solo lo cambias tú.
2. **Qué cuenta como "cumplir el −25 %":**
   - **Propuesta:** las dos condiciones de §2.3: estrés ≤ −25 % y probabilidad ≤ 5 % en 10 años.
   - El 10 % de la revisión 1 era demasiado permisivo para algo que se llama "límite".
   - **Decidido (2026-12-02): sobre la rentabilidad (TWR).** El diagnóstico previo mostró que en euros la caída parece 3-4 veces menor los primeros años (−6 % a −17 % frente a −28 % a −36 %), pero el colchón de las aportaciones desaparece al crecer el patrimonio (−28 % en euros en la historia completa). La caída en euros y frente a lo aportado se publican como información.
3. **España — decidido (2026-12-02):**
   - Banda del 0-15 % de la renta variable, con objetivo del 10 %.
   - El titular fija el peso a partir de la recomendación trimestral de §2.7.
   - Actualizados `CLAUDE.md`, `config/risk_limits.yaml` y `docs/diseno.md`.
4. **Oro — superada por la decisión 9:** el oro entra con un **15 %** en la mezcla elegida (hito 1.3, revisión 3),
   dentro de su banda, con Invesco Physical Gold (8PSG, decisión 10).
   - **Propuesta original:** si no hay datos fiables desde 1971, un peso fijo del 10 % por regla, dentro de su banda del 0-15 %, en vez de optimizarlo con una muestra que empieza en su máximo.
5. **Tendencia — decidido (2026-12-03): fuera de la Fase 1, se aplaza a la Fase 2.** En la Fase 2 se buscará un
   instrumento UCITS invertible con historia propia antes de descartarla del todo.
   - **Propuesta original:** fuera mientras no haya un instrumento UCITS invertible con historia propia. Antes de descartarla del todo, buscar si existe alguno.
6. **ETFs en IBKR o fondos indexados traspasables — decidido (2026-12-03): ETFs en IBKR.** No hay ningún fondo
   traspasable de oro físico, las plataformas de fondos no tienen API (el sistema no podría actuar solo) y el ahorro
   máximo de los fondos es de un 1 % en 10 años (`docs/plan_hito_1_6.md` §9).
   - **Propuesta original:** simular las dos opciones en el hito 1.4 y decidir con el resultado.
   - Lo que pesa: el coste por compra, la fiscalidad del rebalanceo y si la ejecución puede automatizarse (IBKR tiene API; las plataformas de fondos, en general, no).
7. **Divisa — decidido (2026-12-03): la propuesta.** Renta variable y oro sin cubrir; bonos en euros.
   - **Propuesta:** renta variable sin cubrir. Para un inversor en euros, el dólar tiende a subir en las crisis y amortigua las caídas; además, cubrir el dólar cuesta hoy la diferencia de tipos entre el dólar y el euro.
   - Bonos: siempre en euros. Oro: sin cubrir.
8. **Benchmark (§14.5) — decidido (2026-12-03):**
   - **Cartera completa:** la mezcla fija 30/35/15/20 sin regla de supervivencia, con la misma operativa (decisión
     10) y neta de costes e impuestos.
   - **Renta variable:** EUNL (MSCI World), neto de costes.
   - Se aparta de la propuesta original («la mejor alternativa simple») porque en el 1.3 ninguna alternativa simple
     cumplía las restricciones. La comparación justa es con la propia mezcla sin nada más; cualquier motor de la Fase 2
     tiene que superarla en neto.
   - **Propuesta original:** la mejor alternativa simple de §2.3 con tus mismas restricciones (banda de España incluida si se mantiene), neta de costes e impuestos.
   - Es el benchmark que pide §14 para que la comparación sea justa.
9. **Perfil — decidido (2026-12-03), provisional:** moderado, con la mezcla 30 % renta variable / 35 % bonos / 15 % oro / 20 % liquidez (hito 1.3, revisión 3, `docs/calidad/2026-12-03_asignacion_rev3.md`). El titular podrá cambiarlo más adelante con las reglas de §15.1.1. `config/risk_limits.yaml` ya recoge su banda.
10. **Forma de invertir — decidida (2026-12-03):** comprar solo cuando lo invertible llegue a 500 € (unas 2-3 aportaciones), con el 20 % de la cartera (toda la liquidez) en el ETF monetario XEON, como pide `config/risk_limits.yaml` («liquidez mínima siempre invertida en letras o monetarios»), y en efectivo solo el colchón natural (lo acumulado hasta el umbral y la reserva del IRPF); tarifa **fija** de IBKR. La versión inicial dejaba el 5 % en efectivo por un error de interpretación; corregido en la revisión 2 del preregistro 1.4 (`docs/calidad/2026-12-03_operativa_rev2.md`: +0,41 % más y algo menos de riesgo). Las ventas por banda y por límite se revisan cada mes. Oro con Invesco Physical Gold (8PSG) en lugar de Xetra-Gold, que no se puede comprar en España. Resultado de los ensayos del hito 1.4: +1,97 % de patrimonio mediano a 10 años frente a la forma anterior, casi todo por el monetario (`docs/calidad/2026-12-03_operativa.md`). Antes de usar dinero real: comprobar en IBKR que se pueden comprar EUNL, SXRP, 8PSG, XEON y LYXIB (KID en español).

## Qué cambió y por qué (revisión 4)

| Revisión 3 | Revisión 4 | Motivo |
|---|---|---|
| Rebalanceo solo con aportaciones, sin ventas | Venta si la renta variable supera el objetivo en más de 7,5 pp, con IRPF simulado | Sin ventas, el 60/40 derivó al 69-72 % de renta variable (diagnóstico registrado) |
| Techo sobre el objetivo | Techo sobre el peso real | La deriva hace que el riesgo real supere al del objetivo |
| −25 %: medida por decidir | TWR | Decisión del titular con el diagnóstico |
| Moderado 30-60 % | 30-50 % | Decisión del titular |

## Qué cambió y por qué (revisión 3, tras el hito 0.9)

| Revisión 2 | Revisión 3 | Motivo |
|---|---|---|
| Fuera de muestra: elegir y evaluar el crecimiento en mitades cruzadas | Comprobar fuera de muestra que se cumple el **límite de caída** | Con rentabilidades declaradas, lo que se elige con la historia es el riesgo; evaluar el crecimiento histórico reintroducía el sesgo de los bonos de §2.1 |
| Reserva de los últimos 3 años | Sin reserva; la prueba real es el paper trading | Esos años ya se vieron en el informe 0.8: no eran una reserva |
| Simulación sin política de rebalanceo explícita | Con tu política real (aportaciones, sin ventas) | Una cartera rebalanceada cada mes cae menos que la que tendrías: subestimaba el riesgo |
| España dentro de la optimización (implícito) | Fija por el titular, con sensibilidad 0-15 % | Decisión 3 |
| Sin decir que la elección será "el máximo riesgo que cabe" | Dicho, con sensibilidad a la prima | Transparencia: el resultado no depende de afinar la prima |
| Validación del simulador sin tolerancia | Tolerancia fijada antes de ejecutar | Evitar ajustar el criterio a posteriori |
| Familias sin concretar | `fase1_asignacion`, declarada antes del primer ensayo | Registro del hito 0.9 |
| — | Expectativa previa: probablemente gane una mezcla simple | PBO de 0,43 en el informe 0.8 |

## Qué cambió y por qué (revisión 2, frente a la revisión 1)

| Revisión 1 | Revisión 2 | Motivo |
|---|---|---|
| Renta variable del 20 al 90 % | Del 30 al 60 % (los límites que ya había) | Contradecía `config/risk_limits.yaml` y el perfil moderado |
| Rentabilidades sacadas del histórico | Riesgo del histórico; rentabilidad con supuestos declarados | Los bonos de 1980-2020 no pueden repetirse; elegir lo que mejor fue es sobreajuste |
| Probabilidad ≤ 10 % | Estrés ≤ −25 % y probabilidad ≤ 5 % | El bootstrap no genera crisis peores que las de la muestra; un 10 % es demasiado permisivo para un límite |
| Oro optimizado desde 1980 | Serie desde 1971 o peso fijo | La muestra empieza en el máximo histórico del oro |
| Señales tácticas D1 en la fase | Fuera | No son ejecutables con tus aportaciones y ya se miraron en la Fase 0 |
| El hito 1.0 cerraba los pendientes de la Fase 0 dentro de la Fase 1 | Hito 0.9 dentro de la Fase 0 | Regla del proyecto |
| Solo ETFs en IBKR | Se añade la comparación con fondos traspasables | Con 250 € al mes, las comisiones y la fiscalidad del rebalanceo pesan más que la optimización |
| Sin benchmark ni frecuencia de compra | Los dos incluidos | Faltaban: el benchmark era una decisión abierta (§14.5) |
