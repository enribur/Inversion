# Plan del hito 1.3 — Preregistro y elección de la asignación (BORRADOR, revisión 1)

**Estado:** pendiente de aprobación del titular (2026-12-02).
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

## 3. Margen por medir solo a fin de mes (mi recomendación)

**El problema:** el margen fijo del hito 1.2 (≈ 10 pp con un 60 % de renta variable) es el peor caso de toda la historia (diagnóstico §2). Además penaliza igual las caídas lentas, en las que la diferencia diaria-mensual es de 1-4 pp, que las rápidas. Sumado a todo, la probabilidad de superar el límite del 60/40 pasa del 35 % al 77 %. Restringiría la elección por una medida exagerada, no por riesgo real.

**Recomendación: un cociente en lugar de una suma, sacado de la historia.**
- La caída diaria estimada es la caída mensual multiplicada por un cociente k.
- **En el bootstrap,** cada trayectoria recibe un k sorteado de la distribución histórica: los cocientes diaria/mensual de las ventanas de 10 años del S&P 500 (desde 1928), el DAX y el EuroStoxx 50, con el mismo peso para cada índice, al peso de renta variable de la mezcla (interpolado entre 25, 40, 60 y 100 %). Así, una de cada diez trayectorias recibe un desplome rápido como el de 2020, sin decidir a mano qué percentil usar.
- **En las crisis históricas,** k es el medido en esa misma crisis con el peor de los índices disponibles:

  | Crisis | k |
  |---|---|
  | 1973-74 | 1,02 (S&P) |
  | 2000-03 | 1,06 (EuroStoxx) |
  | 2007-09 | 1,07 (S&P) |
  | 2022 | 1,04 (EuroStoxx) |

- **En el escenario sintético,** k es la mediana histórica. El sintético ya es una caída extrema en profundidad, y sumarle además la velocidad extrema de 2020 iría más allá de cualquier crisis observada.
- **Debilidades declaradas:**
  - el k sorteado es independiente de la trayectoria, cuando en la realidad las crisis rápidas y las lentas tienen formas distintas;
  - las ventanas de los dos índices europeos se solapan;
  - las carteras del diagnóstico no incluyen las caídas de los bonos.
- **Alternativas, por si prefieres otra:**
  - (a) el margen fijo del 1.2, el más prudente;
  - (c) la mitad del margen fijo, que es arbitraria.

  Con cualquiera de las tres, el informe dará también las otras dos como sensibilidad.

## 4. Comisión mínima en la caída (mi recomendación)

- **El problema:** con 100 € iniciales, los 3 € de comisión mínima hunden el TWR de los primeros meses. En el 60/40 eso sube la probabilidad de caída de un 30,7 % a un 35,3 %. Es caída por costes, no por mercado, y depende de la frecuencia de compra, que se decide en el hito 1.4.
- **Recomendación:**
  - las **restricciones de riesgo** se miden con la comisión proporcional (0,05 %, sin mínimo);
  - el **patrimonio**, que es el criterio de elección, se mide con la tarifa real, mínimo incluido.

  El hito 1.4 vuelve a comprobar la mezcla elegida con la forma de comprar definitiva y la comisión mínima. Si entonces incumple el límite, se declara.
- **Descartado:** medir la caída desde el mes 13. Quita también las crisis del primer año, que son riesgo real.

## 5. Restricciones (las dos deben cumplirse)

**(a) Crisis.** En cada escenario, la caída del TWR multiplicada por su k no supera el límite del perfil.
- Escenarios: 1973-74 (con el oro real y con el oro rindiendo como la liquidez; manda el peor), 2000-03, 2007-09, 2022 y el sintético.
- Se parte de 30.000 €, con la renta variable en el borde de su banda (objetivo + 7,5 pp, sin pasar su techo) y con tu política durante la crisis.

**(b) Bootstrap.** La probabilidad de que la caída del TWR multiplicada por k supere el límite en 10 años es ≤ 5 %. Manda el peor de cuatro casos:
- bloques de 12-24 meses o de 36 meses;
- historia completa (1972-2026) o solo 1999-2026, donde el tipo de cambio ya no es una media mensual (`docs/plan_hito_1_1.md` §6).

## 6. Elección

- **Criterio:** entre las mezclas del perfil que cumplen las dos restricciones, la de **mayor patrimonio mediano a 10 años tras vender todo y pagar el IRPF latente**, con costes reales.
- **A cada prima** (2 %, 3,5 % y 5 %) le sale una elección. Las restricciones se evalúan a cada prima, porque la probabilidad de caída depende de ella.
- **Estabilidad:** si las elecciones de las tres primas se separan más de un punto de la rejilla (5 pp en alguna clase), se declara y **se elige la de la prima del 2 %.** Si no se separan, se elige la de la prima central.
- **Si ninguna mezcla del perfil cumple,** el sistema se abstiene para ese perfil y lo declara. No se relaja el límite.
- **Lo esperable** (plan de la fase §2.3): la elección será casi siempre la mezcla con más renta variable que cabe. El oro y la liquidez decidirán cuánto riesgo cabe a igualdad de renta variable.

## 7. Fuera de muestra (mitades cruzadas)

- **Mitades:** A = 1980-2002, B = 2003-2026.
- Se repite la elección con el bootstrap de cada mitad y la prima central. Las crisis no cambian, porque son deterministas.
- **Comprobación cruzada:** la elegida con A se evalúa con el bootstrap de B, y al revés.
- **Elección final:** la más prudente entre la de la historia completa y, si alguna comprobación cruzada falla o las dos mitades se separan más de 10 pp de renta variable, las de las mitades.
  - "Más prudente" significa menos renta variable y, a igualdad, menor probabilidad de caída.
- **Declarado:** no hay datos sin mirar. La prueba fuera de muestra de verdad es el paper trading (plan de la fase §3).

## 8. Alternativas de control y regla frente a ellas

**Alternativas** (preregistradas; también son ensayos):
- 40/55/0/5 (renta variable / bonos / oro / liquidez);
- 50/35/10/5;
- cartera permanente (25/25/25/25);
- paridad de riesgo: pesos inversos a la volatilidad histórica de la renta variable, los bonos y el oro, con un 5 % de liquidez;
- los tres perfiles orientativos del plan de la fase (25/50/10/15, 40/40/10/10 y 60/25/10/5);
- **un fondo multiactivo:** la mezcla elegida, reequilibrada cada mes sin IRPF por el reequilibrio y sin comisión de compra, con un 0,25 % de gastos anuales más. Es un supuesto declarado; los datos de un fondo real, en el hito 1.4.

**Regla:** la elegida se adopta solo si supera a la mejor alternativa que cumple el mismo límite en las tres primas, sin una probabilidad de caída mayor. "Supera" se mide en patrimonio mediano neto e incluye las dos condiciones:
- el límite inferior del intervalo del 95 % de la diferencia por trayectoria es mayor que cero (bootstrap emparejado, con las mismas trayectorias);
- la diferencia es de al menos el 1 % del patrimonio mediano.

Si no la supera, se adopta la alternativa simple. Las dos salidas son válidas, y la expectativa previa es que gane una simple.

## 9. Registro y sobreajuste

- **Antes del primer ensayo:** un commit que añade `fase1_asignacion` (`seleccion: true`) a `config/familias.yaml` y `config/preregistro_fase1.yaml`, con todo lo de este plan en números. El script lee ese fichero, y comprueba que está en git y sin cambios antes de ejecutar.
- **Una configuración por mezcla.** Las primas, los bloques, las submuestras y las mitades son variantes de la misma configuración.
- **Deflated Sharpe y PBO,** con N bruto y efectivo. Se calculan sobre la serie histórica de cada mezcla (1972-2026, con tu política, sin desmediar), porque la serie de una trayectoria simulada no sirve para eso. Informan, no deciden (plan de la fase §0).

## 10. Ejecución

- 216 mezclas, 8 alternativas y unas 16 simulaciones de 10.000 trayectorias por mezcla: unas 3.700, de unos 4 segundos cada una.
- **En paralelo** en los núcleos del Mac mini. Con semillas fijas el resultado no depende del orden. Unos 40-60 minutos.
- **Informe:** `docs/calidad/<fecha>_asignacion.md`, con:
  - la elegida de cada perfil;
  - por qué se eligió y qué la limita (qué restricción y qué escenario);
  - las sensibilidades (prima, margen, España, comisión mínima);
  - las mitades cruzadas;
  - las alternativas;
  - el Deflated Sharpe y la PBO.

## 11. Tests

- **Rejilla:** 216 mezclas, todas dentro de los límites; los perfiles solo eligen dentro de su banda.
- **Regla de elección** con casos inventados: abstención si nada cumple; elección de la prima baja si las primas se separan; prudencia en las mitades.
- **El cociente k:**
  - su sorteo es reproducible;
  - la distribución sale de las ventanas preregistradas;
  - los k de las crisis son los de la tabla.
- **El preregistro:** el script se niega a ejecutar si `config/preregistro_fase1.yaml` no está en git o tiene cambios.
- **No-lookahead:** los datos posteriores a la fecha del cálculo no cambian la elección.

## 12. Riesgos y sesgos

| Riesgo | Arreglo |
|---|---|
| Elegir mirando resultados | Preregistro en git antes del primer ensayo; solo se han visto el 60/40 y la cartera permanente |
| Ver el diagnóstico del margen antes de fijar el método | Los cocientes salen de índices (renta variable más un activo sin rentabilidad), no de candidatas. Los k de las crisis quedan fijados ahora, antes de ver ninguna candidata |
| La elección depende de primas inciertas | Tres primas; si se separan, la más baja |
| El bootstrap infravalora las crisis largas (calibración del 1.2) | Las crisis deterministas restringen por separado; bloques de 36; submuestra 1999-2026 |
| 216 ensayos producen un "ganador" por azar | Con las rentabilidades declaradas, lo único que se elige es el riesgo; el Deflated Sharpe y la PBO se publican; regla frente a alternativas simples |
| El oro de los años 70 favorece al oro | El escenario de 1973-74 con el oro como liquidez; manda el peor |

## 13. Lo que necesito que decidas

1. ¿Apruebas el plan?
2. **Margen (§3):** ¿el cociente sacado de la historia (mi recomendación), el margen fijo del 1.2 o la mitad?
3. **Comisión mínima (§4):** ¿las restricciones de riesgo se miden sin el mínimo de 3 € (mi recomendación) o con él?
4. **Pendiente del 1.2:** ¿corrijo el fallo de la liquidez objetivo también en la política antigua de "aportaciones" y regenero las variantes "titular" del informe 0.8?
