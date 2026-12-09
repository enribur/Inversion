# Plan del hito 1.3 — Preregistro y elección de la asignación (BORRADOR, revisión 2)

**Estado:** ejecutado; la Fase 1 se cerró el 2026-12-03 (`docs/plan_fase1.md`). Antes decía «pendiente de aprobación del titular (2026-12-02)». Los cambios frente a la revisión 1 están al final.
**Referencias:**
- `docs/plan_fase1.md` §2.3 (criterio), §2.5 (tres perfiles) y §3 (fuera de muestra);
- `docs/plan_hito_1_2.md` §12 (simulador);
- `docs/calidad/2026-12-02_simulador.md`;
- `docs/calidad/2026-12-02_diagnostico_margen.md`.

**Qué es preregistrar:** todo lo de este documento se fija por escrito y se sube a git **antes** de calcular una sola mezcla candidata: la rejilla, las restricciones, las primas, la regla de elección, las alternativas y la familia de ensayos. Después no se cambia nada sin declararlo y sin que el cambio cuente como ensayo nuevo.

**Hasta hoy solo se han calculado mezclas ya vistas** en la Fase 0 (60/40 y cartera permanente) y carteras de índice más un activo sin rentabilidad para el diagnóstico del margen. Ninguna candidata.

## 1. Qué se elige

La asignación estratégica de los **tres perfiles**. Los tres eligen de la misma rejilla, comparten familia y contador de ensayos, y tú eliges perfil viendo los tres.

| Perfil | Caída máxima (TWR) | Banda de renta variable |
|---|---|---|
| Prudente | −15 % | 15-35 % |
| Moderado | −25 % | 30-50 % (`config/risk_limits.yaml`) |
| Dinámico | −35 % | 45-70 % |

## 2. Rejilla de candidatas (pasos de 5 pp)

- **Renta variable total** (global + España): del 15 % al 70 %. España es fija, el 10 % de la renta variable (§2.7 del plan de la fase). Sensibilidad al 0 % y al 15 %, solo para la mezcla elegida.
- **Oro:** 0, 5, 10 o 15 %. **Novedad frente al plan de la fase:** allí el oro iba fijo al 10 % salvo que apareciesen datos desde 1971. Aparecieron en el hito 1.1, así que el oro entra en la rejilla dentro de su banda (0-15 %).
- **Liquidez:** del 5 % (el mínimo) al 25 %.
- **Bonos 3-7 años:** lo que queda, entre el 0 % y el 60 % (su límite exterior).

Son **216 mezclas.** Cada una cuenta como un ensayo (configuración) de la familia `fase1_asignacion`. Cada perfil solo puede elegir dentro de su banda de renta variable.

## 3. La caída dentro de cada mes: medida, no estimada

**El problema.** El simulador solo ve el fin de cada mes y se pierde la caída que ocurre dentro del mes, como en marzo de 2020. La revisión 1 proponía multiplicar la caída mensual por un cociente k sorteado de la historia. **Esa propuesta tenía dos fallos:**
1. **El k se sorteaba sin relación con la trayectoria.** Una trayectoria que vuelve a vivir marzo de 2020 podía recibir k = 1,02, y una tranquila podía recibir k = 1,4. El riesgo quedaba bien en promedio y mal justo en las trayectorias que importan.
2. **Los cocientes más altos salen de ventanas con caídas pequeñas.** Pasar de −8 % a −12 % da 1,5 y no tiene importancia, pero aplicado a una caída del −20 % la lleva al −30 %. Se ve en el diagnóstico: el cociente es mayor con menos renta variable (mediana de 1,15 con un 25 % frente a 1,11 con un 60 %).

**Propuesta: llevar con cada mes de la historia su recorrido diario.**
- El bootstrap ya remuestrea meses históricos concretos. A cada uno se le adjunta el recorrido diario de cada clase dentro de ese mes.
- Dentro del mes el simulador no opera, así que la cartera es de comprar y mantener. Su valor diario es la suma de las posiciones del inicio del mes por el recorrido de cada clase. **Es exacto, no una aproximación**, dados los recorridos.
- **La caída del TWR se mide sobre la serie diaria así reconstruida,** con los máximos y mínimos dentro del mes.
- **Desmediado coherente:** cada recorrido se ajusta para que termine en la rentabilidad simulada del mes. Se conserva su forma y se cambia su deriva lineal en logaritmos (un "puente" entre el inicio y el fin del mes).
- **Ventajas:**
  - cuando una trayectoria saca marzo de 2020 o octubre de 1987, tiene su desplome rápido, y cuando saca 2008, su caída lenta;
  - no hay ningún parámetro que elegir;
  - **ya no hace falta el margen.**
- **Datos diarios por clase:**

  | Clase | Datos diarios |
  |---|---|
  | Renta variable global | EUNL desde 2009-10. Antes, un índice sustituto: 60 % S&P 500 (pasado a euros con el cambio diario desde 1999) y 40 % Europa (EuroStoxx 50 neto desde 1987; DAX de 1980 a 1986). De 1972 a 1979, el S&P 500 solo |
  | España | IBEX 35 desde 1991-09 |
  | Oro | 4GLD desde 2008. De 1999 a 2008, el oro en USD pasado a euros. Antes, el fixing de Fráncfort en DEM |
  | Bonos | SXRP desde 2010. De 2004 a 2010, el tipo a 5 años de la curva euro (variación diaria × duración). **Antes de 2004 no hay datos diarios:** el bono se reparte por igual entre los días del mes. Es un supuesto declarado y algo optimista, aunque la volatilidad de los bonos es de un 4 % frente al 16 % de la renta variable |

- **Las crisis históricas** usan sus recorridos diarios reales. **El sintético** usa los recorridos de 2007-10 a 2009-03 (18 meses, como el escenario), ajustados a sus rentabilidades.
- **Validación preregistrada** (`validacion_motor`, antes de cualquier candidata), con el 60/40 y la cartera permanente, que ya están vistos:
  - la caída diaria reconstruida por el simulador con la historia real de 2010-10 a 2026-11 frente a la del motor diario: **−23,0 % y −11,5 %**;
  - tolerancia: 2 pp, la misma que para la caída mensual.

  Si falla, se busca la causa. Si no se encuentra, se vuelve al margen fijo del 1.2: es el más prudente, y la decisión no depende de mí.

## 4. Comisión mínima en la caída

- **El problema:** con 100 € iniciales, los 3 € de comisión mínima hunden el TWR de los primeros meses. En el 60/40 eso sube la probabilidad de caída de un 30,7 % a un 35,3 %. Es caída por costes, no por mercado, y depende de la frecuencia de compra, que se decide en el hito 1.4.
- **Recomendación:**
  - las **restricciones de riesgo** se miden con la comisión proporcional (0,05 %, sin mínimo);
  - el **patrimonio**, que es el criterio de elección, se mide con la tarifa real.

  El hito 1.4 vuelve a comprobar la mezcla elegida con la forma de comprar definitiva y la comisión mínima. Si entonces incumple el límite, se declara.
- **Por qué es mejor que las alternativas:**
  - **Medir con la comisión mínima** hace que la frecuencia de compra (un asunto del 1.4) decida cuánta bolsa cabe (un asunto del 1.3).
  - **Medir desde el mes 13** quita también las crisis del primer año, que son riesgo real.
  - **Invertir el orden (hacer el 1.4 antes)** no funciona: la forma de comprar depende de cuántas clases tenga la mezcla.

## 5. Restricciones (las dos deben cumplirse)

**(a) Crisis.** En cada escenario, la caída diaria del TWR (§3) no supera el límite del perfil.
- Escenarios: 1973-74 (con el oro real y con el oro rindiendo como la liquidez; manda el peor), 2000-03, 2007-09, 2022 y el sintético.
- Se parte de 30.000 €, con la renta variable en el borde de su banda (objetivo + 7,5 pp, sin pasar su techo) y con tu política durante la crisis.

**(b) Bootstrap.** La probabilidad de que la caída diaria del TWR supere el límite en 10 años es ≤ 5 %. Manda el peor de cuatro casos:
- bloques de 12-24 meses o de 36 meses;
- historia completa (1972-2026) o solo 1999-2026, donde el tipo de cambio ya no es una media mensual (`docs/plan_hito_1_1.md` §6). Esta submuestra también evita que el oro de los años 70 decida.

## 6. Elección

- **Criterio:** entre las mezclas del perfil que cumplen las dos restricciones, la de **mayor patrimonio mediano a 10 años tras vender todo y pagar el IRPF latente**, con costes reales.
- **A cada prima** (2 %, 3,5 % y 5 %) le sale una elección. Las restricciones se evalúan a cada prima.
- **Estabilidad entre primas:** si las elecciones se separan más de un punto de la rejilla (5 pp en alguna clase), se declara y **se elige la de la prima del 2 %.** Si no, la de la prima central.
- **Ruido del muestreo (nuevo):**
  - con 10.000 trayectorias, una probabilidad del 5 % se estima con un error típico de ±0,2 pp, así que una mezcla en el 4,9 % y su vecina en el 5,1 % están empatadas;
  - **se repite la elección con una segunda semilla independiente.** Si cambia, se toma la más prudente de las dos.
- **Si ninguna mezcla del perfil cumple,** el sistema se abstiene para ese perfil y lo declara. No se relaja el límite.
- **Se publica qué restricción y qué escenario limitan** cada elección. Si limita el sintético (bolsa −55 % y bonos −15 % a la vez, algo que nunca ha pasado), se da también la elección sin él, como información. **Manda la que incluye el sintético.**
- **Aviso previo:** con el 60/40, el sintético dio una caída del −41 %. Es posible que **el perfil dinámico (−35 %) no tenga ninguna mezcla que cumpla** desde el 45 % de renta variable, y que se abstenga.
- **Lo esperable** (plan de la fase §2.3): la elección será casi siempre la mezcla con más renta variable que cabe. El oro y la liquidez decidirán cuánto riesgo cabe a igualdad de renta variable.

## 7. Fuera de muestra (mitades cruzadas)

- **Mitades:** A = 1980-2002, B = 2003-2026.
- Se repite la elección con el bootstrap de cada mitad y la prima central. Las crisis no cambian, porque son deterministas.
- **Comprobación cruzada:** la elegida con A se evalúa con el bootstrap de B, y al revés.
- **Elección final:** la más prudente entre la de la historia completa y, si alguna comprobación cruzada falla o las dos mitades se separan más de 10 pp de renta variable, las de las mitades.
  - "Más prudente" significa menos renta variable y, a igualdad, menor probabilidad de caída.
- **Declarado:** no hay datos sin mirar. La prueba fuera de muestra de verdad es el paper trading (plan de la fase §3).

## 8. Alternativas de control y regla frente a ellas

**Alternativas que compiten** (preregistradas; también son ensayos):
- 40/55/0/5 (renta variable / bonos / oro / liquidez);
- 50/35/10/5;
- paridad de riesgo: pesos inversos a la volatilidad histórica de la renta variable, los bonos y el oro, con un 5 % de liquidez y sin pasar los límites exteriores;
- los tres perfiles orientativos del plan de la fase: 25/50/10/15, 40/40/10/10 y 60/25/10/5.

**Solo información, no compiten:**
- **La cartera permanente (25/25/25/25):** su 25 % de oro pasa el límite exterior del 15 %.
- **El fondo multiactivo:** la mezcla elegida, reequilibrada cada mes sin IRPF por el reequilibrio y sin comisión de compra, con un 0,25 % de gastos anuales más. Adoptarlo exige tu decisión 6 (fondos frente a ETFs en IBKR), que se trata en el hito 1.4.

**Regla:** la elegida se adopta solo si supera a la mejor alternativa que compite y cumple el mismo límite, **en las tres primas**, sin una probabilidad de caída mayor. "Supera" significa que su patrimonio mediano neto es mayor en al menos un **1,3 %**.
- Ese 1,3 % es lo que suponen 0,25 pp al año en 10 años con tus aportaciones: la precisión con la que se validó el simulador frente al motor. Una diferencia menor no se distingue del error del modelo.
- La revisión 1 usaba un 1 % elegido a ojo. El bootstrap emparejado también se quita: con 10.000 trayectorias comunes, cualquier diferencia sale "significativa", así que no filtraba nada.

Si no la supera, se adopta la alternativa. Las dos salidas son válidas, y la expectativa previa es que gane una simple.

## 9. Registro y sobreajuste

- **Antes del primer ensayo:** un commit que añade `fase1_asignacion` (`seleccion: true`) a `config/familias.yaml` y `config/preregistro_fase1.yaml`, con todo lo de este plan en números. El script lee ese fichero, y comprueba que está en git y sin cambios antes de ejecutar.
- **Una configuración por mezcla.** Las primas, los bloques, las submuestras, las semillas y las mitades son variantes de la misma configuración.
- **Deflated Sharpe y PBO,** con N bruto y efectivo. Se calculan sobre la serie histórica de cada mezcla (1972-2026, con tu política y la comisión proporcional, sin desmediar), porque la serie de una trayectoria simulada no sirve para eso. Informan, no deciden (plan de la fase §0).

## 10. Orden de trabajo

1. **Recorridos diarios por mes** (§3), con sus tests.
2. **Validación de la caída diaria** frente al motor (§3). Si falla, me paro y te lo cuento antes de seguir.
3. **Commit del preregistro.**
4. **Ejecución en paralelo:**
   - 216 mezclas y 6 alternativas;
   - unas 20 simulaciones por mezcla (dos semillas en la historia completa), unas 4.500 en total;
   - entre 1 y 1,5 horas.
5. **Informe** `docs/calidad/<fecha>_asignacion.md`, con:
   - la elegida de cada perfil;
   - qué la limita;
   - las sensibilidades (prima, España, comisión mínima, sin el sintético, y la caída diaria frente al margen fijo del 1.2);
   - las mitades cruzadas;
   - las alternativas;
   - el Deflated Sharpe y la PBO.

## 11. Tests

- **Recorridos diarios:**
  - el puente termina exactamente en la rentabilidad del mes;
  - con recorridos lineales, la caída coincide con la mensual;
  - la cartera intradía es de comprar y mantener: un caso calculado a mano;
  - no-lookahead: los datos diarios posteriores a la fecha del cálculo no cambian nada.
- **Rejilla:** 216 mezclas, todas dentro de los límites; los perfiles solo eligen dentro de su banda.
- **Regla de elección** con casos inventados:
  - abstención si nada cumple;
  - prima baja si las primas se separan;
  - semilla: la más prudente;
  - mitades;
  - umbral del 1,3 % frente a las alternativas.
- **El preregistro:** el script se niega a ejecutar si `config/preregistro_fase1.yaml` no está en git o tiene cambios.

## 12. Riesgos y sesgos

| Riesgo | Arreglo |
|---|---|
| Elegir mirando resultados | Preregistro en git antes del primer ensayo; solo se han visto el 60/40 y la cartera permanente |
| El método de la caída diaria se elige después de ver el diagnóstico | No tiene parámetros que ajustar; se valida con mezclas ya vistas y con tolerancia fijada antes |
| Bonos sin recorrido diario antes de 2004 | Declarado; peso pequeño en la caída. La validación (2010-2026) usa bonos reales |
| El sustituto de la renta variable global antes de 2009 no es el MSCI World | La forma dentro del mes de los mercados desarrollados es muy parecida en las crisis; el puente fija el final del mes al dato real. Declarado |
| El bootstrap infravalora las crisis largas (calibración del 1.2: 23-27 % frente a 37 %) | Las crisis deterministas restringen por separado; bloques de 36; submuestra 1999-2026. **Riesgo residual:** la probabilidad real de superar el límite puede ser mayor que el 5 % estimado |
| La elección depende de primas inciertas | Tres primas; si se separan, la más baja |
| Ruido del Monte Carlo en el borde del 5 % | Segunda semilla; manda la más prudente |
| Un escenario sin base histórica (el sintético) decide la asignación | Se publica cuál limita y la elección sin él; manda la que lo incluye |
| 216 ensayos producen un "ganador" por azar | Con las rentabilidades declaradas, lo único que se elige es el riesgo; Deflated Sharpe y PBO publicados; regla frente a alternativas simples |

## 13. Lo que necesito que decidas

1. ¿Apruebas el plan (revisión 2)?
2. **Caída dentro del mes (§3):** ¿recorridos diarios reales por mes (mi recomendación; si su validación falla, se usa el margen fijo del 1.2)?
3. **Comisión mínima (§4):** ¿las restricciones de riesgo se miden sin el mínimo de 3 € (mi recomendación)?
4. **Política antigua de "aportaciones":** recomiendo **corregirla** y regenerar las variantes "titular" del informe 0.8, con una nota de qué cambia. Un fallo conocido no debe quedarse en el código aunque la Fase 0 esté cerrada. Los ensayos nuevos se registran como variantes de las mismas configuraciones.

## Qué cambió y por qué (frente a la revisión 1)

| Fallo de la revisión 1 | Corrección |
|---|---|
| El k sorteado no tenía relación con la trayectoria: el desplome rápido podía caer en una trayectoria tranquila y no en la que vive 2020 | Recorridos diarios reales adjuntos a cada mes remuestreado (§3) |
| Los cocientes altos salían de ventanas con caídas pequeñas y se aplicaban a caídas grandes | Ídem: ya no hay cocientes |
| Los k de las crisis históricas mezclaban índices (el peor de cada una) | Se usan los recorridos reales de cada crisis |
| El sintético usaba un k elegido a ojo (la mediana) | Usa los recorridos de 2007-2009 |
| No contemplaba el ruido del Monte Carlo en el borde del 5 % | Segunda semilla, manda la más prudente (§6) |
| El umbral del 1 % frente a las alternativas era arbitrario y el bootstrap emparejado no filtraba nada | 1,3 %, la precisión validada del simulador (§8) |
| El fondo multiactivo podía ganar sin tu decisión 6 | Solo información (§8) |
| La cartera permanente competía aunque pasa el límite exterior del oro | Solo información (§8) |
| No avisaba de que el sintético puede decidir la asignación, ni de que el perfil dinámico puede quedarse sin mezcla | Se publica qué restricción limita, la elección sin el sintético, y el aviso (§6) |
| La afirmación "una de cada diez trayectorias recibe un desplome como el de 2020" no estaba comprobada | Eliminada |

## 14. Revisión 3: regla de reserva (aprobada el 2026-12-03)

**Por qué.** La ejecución de la revisión 2 (`docs/calidad/2026-12-02_asignacion.md`) eligió para el dinámico 45/30/10/15. El prudente y el moderado se abstuvieron por una sola restricción, el escenario sintético (bolsa −55 % y bonos −15 % a la vez en 18 meses). Era aritmética:
- la crisis empieza con la renta variable en el borde de su banda (objetivo + 7,5 pp);
- los bonos, que son el lastre de esos perfiles, caen a la vez;
- con el mínimo de renta variable de su banda, ninguna mezcla podía cumplir el límite.

Esta revisión debió hacer esa cuenta antes de la ejecución. Una restricción que nada puede cumplir no ayuda a elegir entre mezclas. Solo dice que el límite del perfil no se puede prometer frente a ese escenario.

**Regla.** Si en un perfil ninguna mezcla de su banda supera el sintético, se elige la que menos pierde en él. Solo compiten las que cumplen todo lo demás:
- las crisis reales con su recorrido diario;
- la probabilidad ≤ 5 % en el peor de los cuatro casos;
- la estabilidad entre primas;
- la segunda semilla;
- las mitades cruzadas.

A igualdad de pérdida, gana la de más patrimonio y, después, la de menos renta variable. Si alguna mezcla supera el sintético, la regla de la revisión 2 no cambia, como en el dinámico. En modo de reserva, una alternativa de control se adopta solo si pierde menos en el sintético.

**Descartado:**
- **El sintético solo como información:** quitaría la única defensa contra una caída conjunta de bolsa y bonos, y relajaría la regla hacia más riesgo después de ver resultados.
- **Un límite propio para el sintético:** el número sería arbitrario.
- **Cambiar los límites de los perfiles:** es una decisión del titular, no técnica.

**Declaración honesta.**
- **El cambio se decide después de ver los resultados.** Va en la dirección de más prudencia, pero antes de aprobarlo ya se conocían las mezclas que menos pierden en el sintético en cada perfil y su probabilidad.
- **No se simulan mezclas nuevas.** Se reutilizan los 303 ensayos de la versión 1 desde MLflow, con los mismos datos. La revisión cuenta como un ensayo más de la familia.
- **El límite de cada perfil se cumple en las crisis reales y en el 95 % de las simulaciones, pero no en el sintético.** El titular lo acepta sabiéndolo.

**Ejecución.** `scripts/asignacion_fase1_rev3.py` se niega a ejecutar si el preregistro no está en git, o si no declara esta revisión.
