# Plan de la Fase 1 — Asignación de activos (BORRADOR, revisión 2)

**Estado:** borrador pendiente de aprobación del titular (2026-12-02). No se escribe código de esta fase hasta que se apruebe.

**Referencias:**
- `docs/diseno.md`: §7 (validación), §12 (puerta), §15.1 (objetivo y pérdida máxima del −25 %) y §18 (capa de asignación).
- `config/risk_limits.yaml`: límites exteriores provisionales del perfil moderado.
- `docs/calidad/2026-12-02_auditoria.md`.

**Cambios respecto a la revisión 1:** al final del documento, en "Qué cambió y por qué".

## 0. Objetivo y puerta

**Objetivo:** decidir qué parte del patrimonio va a cada clase de activo (asignación estratégica, escalón D0). El método tiene que ser defendible fuera de muestra y respetar la pérdida máxima del −25 %. Además, hace falta un modelo de riesgo de la cartera total que sirva de base al Risk Engine.

**Puerta de salida** (§12):
1. **Asignación estratégica:**
   - Se elige con el criterio de §3, fijado antes de ver resultados.
   - Si una mezcla simple la iguala dentro del margen del azar, se adopta la simple.
   - Las dos salidas son válidas.
2. **Modelo de riesgo:** validado con un backtest del VaR/ES (Kupiec y Christoffersen) sobre datos diarios de 2010 a 2026.
3. **Registro:**
   - Todo ensayo queda registrado en MLflow.
   - Cada ensayo cuenta para el Deflated Sharpe y la PBO, ya implementados (hito 0.9).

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

- **Mitades cruzadas:** se elige con 1980-2002 y se evalúa en 2003-2026, y al revés. Las dos mitades son regímenes muy distintos (tipos que bajan desde el 15 % frente a tipos cercanos a cero), así que también se mide si la elección es estable.
- **Reserva:** los últimos 3 años, evaluados una sola vez.
- **Regla de decisión:** la estratégica se adopta solo si gana a la mejor alternativa simple en las dos mitades, por más margen del que da el azar (bootstrap de la diferencia) y sin una probabilidad de caída peor.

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
| **0.9** (cierre de la Fase 0) | Registro en MLflow obligatorio dentro del motor y del simulador; contador de intentos por familia; Deflated Sharpe y PBO; naturaleza `estimacion` en la ingesta de AQR y de las curvas ajustadas; coste proporcional a la rotación en la historia larga; impacto de mercado (modelarlo o corregir el plan) |
| 1.1 | Datos: oro desde 1971 si hay una fuente fiable; IBEX empalmado si entra España; comprobación de las clases |
| 1.2 | Simulador: bootstrap desmediado con rentabilidades esperadas declaradas, costes e IRPF; validado frente al motor diario |
| 1.3 | Preregistro de la rejilla, las restricciones, las alternativas y la regla de decisión; ejecución con mitades cruzadas |
| 1.4 | Tu caso: frecuencia de compra, número de ETFs, ETFs frente a fondos (si se aprueba) |
| 1.5 | Modelo de riesgo y backtest del VaR/ES |
| 1.6 | Informe y revisión de la puerta |

## 8. Decisiones del titular

0. **Cierre de la Fase 0.**
   - **Propuesta:** hacer el hito 0.9 dentro de la Fase 0, no en la Fase 1.
   - La regla del proyecto es no empezar una fase sin cerrar la anterior, y "todo ensayo cuenta para el Deflated Sharpe" era condición de la puerta.
   - En la revisión 1 te propuse lo contrario; me equivoqué.
1. **Límites exteriores:**
   - **Propuesta:** los de los tres perfiles de §2.5. En el moderado, la renta variable pasa del 30-60 % actual al 30-50 %.
   - El resto se queda como en `config/risk_limits.yaml`: bonos 0-60 %, oro 0-15 %, liquidez 5-70 %.
   - La revisión 1 proponía un 20-90 %, que contradecía ese fichero y el perfil moderado de §15.1.1.
   - El fichero solo lo cambias tú.
2. **Qué cuenta como "cumplir el −25 %":**
   - **Propuesta:** las dos condiciones de §2.3: estrés ≤ −25 % y probabilidad ≤ 5 % en 10 años.
   - El 10 % de la revisión 1 era demasiado permisivo para algo que se llama "límite".
   - **Aclaración que necesito:** ¿el −25 % se refiere a la rentabilidad de la cartera (TWR, la medida estándar) o a tu patrimonio en euros? Con aportaciones, la caída en euros es menor. Propongo el TWR, que es la medida más exigente.
3. **España — decidido (2026-12-02):**
   - Banda del 0-15 % de la renta variable, con objetivo del 10 %.
   - El titular fija el peso a partir de la recomendación trimestral de §2.7.
   - Actualizados `CLAUDE.md`, `config/risk_limits.yaml` y `docs/diseno.md`.
4. **Oro:**
   - **Propuesta:** si no hay datos fiables desde 1971, un peso fijo del 10 % por regla, dentro de su banda del 0-15 %, en vez de optimizarlo con una muestra que empieza en su máximo.
5. **Tendencia:**
   - **Propuesta:** fuera mientras no haya un instrumento UCITS invertible con historia propia. Antes de descartarla del todo, buscar si existe alguno.
6. **ETFs en IBKR o fondos indexados traspasables:**
   - **Propuesta:** simular las dos opciones en el hito 1.4 y decidir con el resultado.
   - Lo que pesa: el coste por compra, la fiscalidad del rebalanceo y si la ejecución puede automatizarse (IBKR tiene API; las plataformas de fondos, en general, no).
7. **Divisa:**
   - **Propuesta:** renta variable sin cubrir. Para un inversor en euros, el dólar tiende a subir en las crisis y amortigua las caídas; además, cubrir el dólar cuesta hoy la diferencia de tipos entre el dólar y el euro.
   - Bonos: siempre en euros. Oro: sin cubrir.
8. **Benchmark** (§14.5):
   - **Propuesta:** la mejor alternativa simple de §2.3 con tus mismas restricciones (banda de España incluida si se mantiene), neta de costes e impuestos.
   - Es el benchmark que pide §14 para que la comparación sea justa.

## Qué cambió y por qué (frente a la revisión 1)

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
