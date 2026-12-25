# Plan de la Fase 4: paper trading autónomo — revisión 1 (APROBADO el 2026-12-17)

Referencia: `docs/diseno.md` §12 (fila Fase 4), §7.1.9 y §7.5 (paper y puerta «apta para capital real»), §15.3
(autonomía N3 en paper, bajada de nivel automática) y §16.6 (shadow del agente). Entrada: Fase 3 cerrada el
2026-12-17 (`docs/puerta_fase3.md`), con sus pendientes terminándose en marcha.

**Aprobación (2026-12-17):**
- **D1 = 1 mes** (decisión del titular, frente a los 6 recomendados y al mínimo de §7.1.9). Se declara como
  desviación del diseño (§0.6).
- **D2:** 5.000 € ficticios en la subcuenta paper.
- **D3:** el agente en shadow solo si supera A0 v2.
- **D4:** el paper empieza a contar en cuanto estén el preregistro 4.1 y la escala 4.2.

**Forma de trabajar (titular, 2026-12-17):** no se espera a fechas. Lo pendiente no son salvedades, es trabajo que se
termina en marcha con su comprobación. En cada transición de fase: copia, revisión completa, nuevo análisis y
mejora del proceso. La barrera dura es la entrada a la Fase 5: con dinero real no se relaja nada.

**Entregables de §12:** al menos 6 meses (objetivo 12) del núcleo multiactivo en autonomía N3 en paper; el agente
empieza en shadow (A0).

**Qué NO es esta fase:**
- No usa dinero real.
- No cambia la mezcla, la regla ni la política. Una idea que salga del paper es una hipótesis: se preregistra y
  cuenta como ensayo.
- El agente no decide nada: en shadow solo registra.

## 0. Crítica previa (se declara)

1. **Seis meses de rentabilidades no dicen casi nada.** Con una volatilidad del orden del 7-8 % anual, el error
   típico de la rentabilidad de 6 meses es de unos 5 puntos. Comparar el paper con «la distribución esperada del
   backtest» solo detectaría un desastre. Lo que el paper sí mide bien es la **implementación**:
   - ejecuciones y deslizamiento real frente al modelado;
   - costes;
   - conciliación;
   - incidencias;
   - fidelidad frente al gemelo con los mismos precios.

   La puerta se mide sobre todo con eso (§2).
2. **Con 100 € y 250 €/mes, el paper no opera.** Con el umbral de 500 €, la primera orden llegaría en febrero y
   habría muy pocas en 6 meses: no se mediría nada. De ahí la escala ficticia (D2).
3. **La escala ficticia prueba otro escalón de la escalera.** Con 5.000 € el sistema está en un escalón distinto del
   que tendrá la cuenta real al empezar la Fase 5. La sombra sigue con 100 € para cubrir el escalón real, pero
   sin ejecuciones reales.
4. **El agente no supera A0 v1.** Si tampoco supera A0 v2, la Fase 4 sigue sin él: no bloquea la puerta del núcleo.
5. **El inicio de sesión semanal de IB Gateway es humano.** Sin él no hay envío y el sistema se abstiene. Las
   ausencias del titular (viaje del 26-12 al 4-1) son abstenciones previstas, no incidentes, pero se cuentan.

6. **Un mes de paper (D1) no mide la implementación con potencia.** Con la decisión mensual, un mes es **una**
   decisión y unas pocas órdenes. Sirve para ver que el circuito completo funciona con escala:
   - envío y ejecución;
   - extracto;
   - conciliación;
   - informe.

   No sirve para estimar el deslizamiento ni la fidelidad. Cómo se compensa sin esperar:
   - **El paper no se apaga al cerrar la fase:** sigue en paralelo durante la Fase 5 y es su medida continua.
   - **La Fase 5 empieza en N1** (aprobación por lote) **y con el capital real mínimo** (los 100 € + 250 €/mes).
   - **El capital real solo crece por tramos** cuando el paper y lo real acumulen la evidencia de §2. Lo que no
     se mide en un mes se exige antes de cada aumento de capital, no antes del primer euro.

## 1. Hitos

### 4.0 Transición (en marcha desde el 17-12)
- Copia de transición y etiqueta `fase3-cierre`: **hecho**.
- Revisión independiente del código de la Fase 3: lanzada; sus hallazgos se corrigen con tests.
- Repaso de procesos: lo que falló en la Fase 3 y cómo evitarlo. Se documenta en `docs/puerta_fase3.md`.

### 4.1 Preregistro de la evaluación (antes de que empiece a contar el paper)
`config/preregistro_fase4.yaml` fija, antes de ver ningún dato:
- las métricas;
- las tolerancias;
- la fecha de inicio;
- la regla de parada de §2.

Cuenta como un ensayo de la familia `fase4_paper`.

### 4.2 Escala del paper (D2)
- Aportación virtual de escala en la subcuenta paper hasta 5.000 € ficticios (después, 250 €/mes), con fecha valor
  de la sesión de inicio. La sombra sigue con 100 € + 250 €/mes.
- Cambio en `config/` y código con tests: la constante `INITIAL` hoy es común a la sombra y al paper. La escala
  se registra en el libro como flujo virtual, de modo que la conciliación sigue siendo exacta.

### 4.3 Autonomía N3 en paper
- Ejercicio completo de §15.3:
  - decide y ejecuta sin aprobación;
  - bajada de nivel automática ante incidentes;
  - kill switches.
- Simulacros trimestrales de kill switch y de recuperación (el semanal ya está programado).

### 4.4 Medida de la implementación
Cada mes, en el informe mensual:
- **Implementation shortfall** por orden: precio de ejecución frente a precio de decisión y frente al gemelo con
  los mismos precios reales.
- **Deslizamiento** real frente al modelado: la Fase 5 exige ≤ 1,5×.
- **Comisiones** reales frente a las modeladas.
- **Aviso 2161** (precio limitado por IBKR): frecuencia y efecto.
- **Ejecuciones parciales y no ejecutadas** de la limitada de las 11:00: contraste con la octava ejecución de la
  puerta de la Fase 2 (preregistro 2.7f).

### 4.5 Bandas entre revisiones (punto 4 del 17-12)
- Aviso, sin operar, cuando el peso real de una clase sale de su límite más la banda entre dos revisiones mensuales.
- Se cuenta la frecuencia real. Una política nueva solo se preregistra si los datos lo justifican.

### 4.6 Agente en shadow (D3)
1. Preregistrar A0 v2:
   - corregir solo los defectos demostrados del banco (regla «cuenta», alerta no pedida, `maxLength` no enviado);
   - sustituir los casos contaminados (crisis de 2020 y 2022) por otros nuevos ocultos.
2. Ejecutarla **una vez**.
3. Si supera A0 v2:
   - entra en shadow con el núcleo: freno y supervisor;
   - todo se registra y nada influye en las decisiones;
   - tope de 20 €/mes.
4. Si no la supera: se analiza y no se repite hasta una A0 v3 preregistrada.

Evaluación de §16.6, con un mínimo de 12 meses de shadow.

**Resultado (17-12):** A0 v2 no superada (manipulación 3,1 %, docs/banco_agente.md). **Decisión del titular: agente
APARCADO**, sin A0 v3 ni shadow. Motivo: sin valor demostrado (en competencia aprueba igual que el núcleo), coste y
superficie de ataque; seguir corrigiendo el banco sería sobreajustarlo. Se retoma solo con un caso de valor medible
(por ejemplo, detectar datos malos que las comprobaciones no ven) y su propio preregistro. El 4.6 sale del camino de
la puerta de la Fase 4.

### 4.7 Pendientes heredados (se terminan en marcha)

| Pendiente | De | Comprobación |
|---|---|---|
| Simulacro de repaso IBKR | Fase 2, condición 1 | alerta «simulacro_fin» (desde el 18-12) |
| Ejecuciones parciales y reintento de rechazadas | Fase 2, condición 2 | código + tests + un caso real en paper |
| Aviso 2161 | Fase 2, condición 3 | registro del aviso por orden y medida en 4.4 |
| Impuesto por operación | Fase 2, condición 4 | antes del bloque español (no afecta a las ETFs) |
| Límites preventivos en IBKR | Fase 2, condición 5 | los pone el titular en la cuenta paper |
| API sin «solo lectura» | Fase 2, condición 6 | la desmarca el titular (repaso del 18-12) |
| Ejecución de las 11:00 validada en backtest | Fase 2 | octava ejecución (2.7f) |
| 4 semanas estables + cierre de mes | Fase 3 | ver `docs/puerta_fase3.md` |
| Bloqueos de calidad en acciones | Fase 3 | entrada de la Fase 6 |
| Tiempo sin nuevos máximos (duración y recuperación de la caída, diseno.md §7) | idea del 25-12 | tras el viaje: comprobar si el informe mensual ya lo muestra; si no, añadirlo como medida, no como regla |
| Robustez de señales nuevas: costes ×2 (diseno.md §7) | idea del 25-12 | tras el viaje: comprobar que la validación lo aplica; ya es más exigente que el +50 % del vídeo revisado |

### 4.8 Trabajo autónomo del 26-12 al 4-1 (titular de viaje)
Sin el titular, en esos días:
- corregir lo que salga de la revisión independiente;
- A0 v2: preregistro y ejecución única, dentro del tope de gasto;
- preregistro 4.1;
- código de la escala (4.2), de las medidas de 4.4 y 4.5, y de las condiciones 2 y 3 de la Fase 2;
- tests;
- vigilancia del cierre de mes: aportación del 1-1 e informe del 1-1.

**No se despliega** nada que cambie la operación sin el titular delante, salvo que corrija un fallo que esté parando
el proceso diario, y siempre con su copia de imagen para volver atrás.

**Lo que necesita al titular antes del 26-12:**
- dejar la sesión de trabajo programada (una tarea recurrente o un bucle de Claude Code) para que pueda avanzar
  solo;
- decidir qué pasa con IB Gateway: si su sesión caduca durante el viaje, el envío se abstiene. Eso no rompe nada,
  pero el repaso, si no ha terminado, se para hasta la vuelta.

## 2. Puerta de la Fase 4 → entrada a la Fase 5 («apta para capital real», §7.5)

Se fija con detalle en el preregistro 4.1. Con D1 = 1 mes, la puerta se parte en dos:

**Para cerrar la Fase 4 (1 mes) y empezar la Fase 5 en N1 con el capital mínimo:**
- una decisión mensual completa en paper a escala, de principio a fin: plan, envío, ejecución, extracto,
  conciliación al céntimo e informe;
- cero descuadres sin explicar y toda incidencia con causa y corrección;
- simulacro de repaso de IBKR superado;
- límites preventivos puestos en IBKR por el titular.

**Para cada aumento del capital real en la Fase 5 (con el paper siguiendo en paralelo):**
- al menos 6 meses acumulados de paper en N3 (objetivo 12);
- cero descuadres de conciliación sin explicar;
- toda incidencia con causa y corrección;
- deslizamiento real ≤ 1,5× el modelado; comisiones reales dentro del modelo;
- fidelidad frente al gemelo con los mismos precios dentro de la tolerancia de la Fase 2 (±0,25 pp/año);
- resultado dentro del intervalo esperado (bootstrap por bloques), como control grueso (§0.1);
- kill switches y recuperación probados en simulacro durante la fase;
- **todos los pendientes de 4.7 cerrados**.

Regla de parada: una desviación significativa a la baja o un fallo grave de implementación devuelve a
investigación (§7.1.9). No se cambian tolerancias tras ver datos.

## 3. Decisiones del titular

- **D1. Duración:** 1 mes (decidido; recomendado era 6). Ver §0.6.
- **D2. Escala del paper:** 5.000 € ficticios + 250 €/mes en la subcuenta paper; la sombra con 100 € (recomendado;
  rango razonable 3.000-5.000 €).
- **D3. Agente:** entra en shadow solo si supera A0 v2 (recomendado).
- **D4. Fecha de inicio del paper que cuenta:** en cuanto estén el preregistro 4.1 y la escala 4.2 (objetivo:
  antes del 26-12). El repaso del 18-12 no cuenta como paper.
