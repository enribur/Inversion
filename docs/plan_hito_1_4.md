# Plan del hito 1.4: tu forma de invertir (revisión 1, pendiente de aprobación)

**Punto de partida.** El perfil es el moderado, con la mezcla 30 % renta variable / 35 % bonos / 15 % oro / 20 % liquidez (`docs/calidad/2026-12-03_asignacion_rev3.md`). Lo decidiste el 2026-12-03 de forma provisional. La mezcla **no se toca** en este hito. Aquí se decide **cómo** se compra y se mantiene, y se vuelve a comprobar que esa forma de comprar sigue cumpliendo el −25 %. Es lo que el hito 1.3 dejó pendiente (su §3).

**Por qué importa más que la mezcla.** Con 250 € al mes, cada orden de IBKR (tarifa fija) cuesta como mínimo 3 €, un 1,2 % de la compra. La diferencia de patrimonio entre las mezclas razonables del 1.3 fue del 1-3 % a 10 años. Las decisiones operativas mueven cifras parecidas o mayores.

## 1. Qué se decide

| # | Decisión | Opciones que se simulan |
|---|---|---|
| A | Frecuencia de compra | Cada mes (como ahora); cada 2 meses; cada 3 meses; o comprar cuando lo invertible llegue a 600 € |
| B | Dónde está la liquidez por encima del mínimo | En efectivo en IBKR (como ahora); o en un ETF monetario (€STR) |
| C | ETFs en IBKR o fondos indexados traspasables (decisión 6 del plan de la fase) | Los dos, si apruebas incluir los fondos (§5) |
| D | Venta del oro por su tope | Medir cuánto cuesta; las opciones se presentan con el resultado (§6) |
| E | España (3 % de la cartera) | Información para tu decisión trimestral: coste de mantenerla con este patrimonio |

**Fuera de este hito:**
- **Comparar 2 ETFs.** Quitar el oro o los bonos cambiaría la mezcla del 1.3 y anularía sus comprobaciones. Se compara 4 frente a 3, y solo como información (E).
- **La mezcla y los límites.** No cambian.

## 2. Hallazgos que justifican B y D (comprobados en el código)

- **La liquidez no rinde.** IBKR no paga intereses por los primeros 10.000 € de efectivo, y por encima prorratea hasta los 100.000 € de patrimonio (`config/costes.yaml`; regla aún no verificada en su web). Tu 20 % de liquidez no rendirá nada durante años. Con el €STR al 2,44 %, eso supone unas décimas de rentabilidad al año sobre toda la cartera. Un ETF monetario rinde aproximadamente el €STR menos sus gastos, pero cada compra paga comisión. El mínimo del 5 % se queda siempre en efectivo: la liquidez mínima de CLAUDE.md es efectivo, no un fondo.
- **El oro se vende por cualquier exceso.** La regla vende cualquier clase que pase su límite exterior, sin margen, y vuelve a su objetivo. Con el oro al 15 %, igual a su límite, cualquier subida del oro provoca una venta: una orden más (3 € mínimo), IRPF y una compra de renta variable. En el sintético añadió 1,4 puntos de caída.

## 3. Cambios en el simulador (con tests de casos a mano)

1. **Frecuencia.** Las aportaciones se acumulan como liquidez y se compra solo en los meses que toca, o cuando se supera el umbral. Las ventas por banda o por tope se revisan en los mismos meses. **Test de regresión:** con frecuencia mensual, resultados idénticos a los del 1.3.
2. **Clase monetaria.** Su rentabilidad declarada es el €STR menos sus gastos, sin volatilidad propia; con recorrido diario lineal, sin forma propia. Recibe la liquidez por encima del mínimo y paga comisión y spread como cualquier ETF.
3. **Modo fondos** (si se aprueba §5):
   - sin comisión por compra ni spread;
   - gastos anuales propios de cada fondo;
   - los traspasos no tributan: el coste fiscal pasa al fondo de destino, y el IRPF latente final se calcula sobre la plusvalía total;
   - sin retención anual por los dividendos españoles, porque el fondo acumula.
   - Las clases sin fondo traspasable siguen como ETF o ETC en IBKR.
4. **Contador de ventas por tope** y de su coste (comisión, spread e IRPF), por trayectoria.
5. **Test de no-lookahead.** Ninguna variable nueva usa datos posteriores a la fecha de decisión. Las rentabilidades declaradas siguen viniendo de los tipos conocidos en `as_of`.

**Validación.** La frecuencia mensual reproduce exactamente el 1.3. La comisión mínima ya está validada frente al motor diario (hito 1.2). La compra cada N meses y la clase monetaria se validan con casos a mano. El motor diario no tiene esas políticas, y añadirlas solo para validar sería desproporcionado.

## 4. Datos que hay que conseguir (sin ellos, el sistema se abstiene)

| Dato | Fuente | Si no se puede verificar |
|---|---|---|
| ETF monetario €STR (gastos, spread, si acumula, bolsa) | Ficha oficial del emisor y su documento de datos fundamentales (KID) | B queda como hipótesis y no se adopta |
| Fondos indexados traspasables: renta variable global, bonos euro 3-7 años (gastos, plataforma, mínimos) | Fichas oficiales y CNMV | C queda como hipótesis y no se adopta |
| ¿Hay oro físico en fondo traspasable? | CNMV | Se supone que no: el oro sigue en IBKR (dos plataformas) |
| Tarifa escalonada de IBKR (1,25 €, sin verificar) | Web de IBKR | Solo sensibilidad, como ahora |

Datos públicos, sin ningún dato tuyo en las consultas. Se guardan en `config/costes.yaml` con `verificado: true/false` y la fecha de consulta.

## 5. Fondos traspasables: necesito tu permiso para incluirlos

Chocan con la decisión de diseño «IBKR solo con ETFs».

**A favor:**
- sin comisión por compra, con importes fraccionados;
- rebalancear entre fondos no tributa.

**En contra:**
- la ejecución no se puede automatizar, porque las plataformas de fondos no tienen API y la Fase 5 ejecuta por la de IBKR;
- harían falta dos plataformas, porque el oro no tiene fondo físico traspasable conocido;
- los gastos de algunos fondos son algo mayores.

**Propuesta:** simularlos como alternativa que compite. Si ganan, la decisión sigue siendo tuya, porque pesan cosas que el simulador no mide (automatización, dos plataformas).

## 6. Preregistro y regla de elección

- **Familia `fase1_operativa`** (`seleccion: true`), declarada en `config/familias.yaml` con `config/preregistro_1_4.yaml`, en un commit anterior al primer ensayo.
- **Variantes:** A (4) × B (2) × C (1 o 2) = de 8 a 16. Mismos datos, mismas rentabilidades declaradas (primas del 2 %, 3,5 % y 5 %), mismas semillas, 10.000 trayectorias × 120 meses, números aleatorios comunes.
- **Restricción de riesgo, ahora con los costes definitivos**, comisión mínima incluida:
  - probabilidad de superar el −25 % ≤ 5 % en el peor de los cuatro casos (bloques × submuestras);
  - las crisis reales dentro del límite.
  - El sintético se publica, con la regla de reserva del 1.3.
- **Elección:** el mayor patrimonio mediano neto de IRPF latente entre las variantes que cumplen, en las tres primas.
  - Si la mejor supera a la actual (mensual, efectivo en IBKR, ETFs) por **menos del 0,3 %**, se queda la actual, que es más simple.
  - **Por qué el 0,3 % y no el 1,3 % del 1.3.** Aquí las diferencias son sobre todo costes deterministas, que el simulador calcula igual que el motor (validado). Las trayectorias son las mismas para todas las variantes, así que el ruido de la comparación es pequeño. El 1,3 % medía otra cosa: el error del simulador al comparar mezclas con riesgos distintos.
- **D (tope del oro):** se publica cuántas ventas provoca, su coste y su efecto en el riesgo. Si el coste supera el 0,3 % del patrimonio, te propongo las opciones antes de cambiar nada. Las dos posibles son bajar el objetivo del oro, que exige volver a comprobar la mezcla, o un margen de tolerancia en el tope, que exige tu confirmación porque toca `config/risk_limits.yaml`.
- **Recomprobación.** La forma de comprar elegida se aplica a la mezcla moderada. Si incumple el −25 %, se declara y te lo planteo (plan 1.3, §3).

## 7. Riesgos y sesgos

| Riesgo | Cómo se trata |
|---|---|
| Elegir la frecuencia por ruido | Números aleatorios comunes, umbral del 0,3 % y preferencia por la opción actual |
| Datos de fondos o del monetario inventados o desfasados | Solo fuentes oficiales con fecha; sin datos, abstención |
| Comprar cada 3 meses deja el dinero parado | Se mide: la liquidez acumulada no rinde por debajo de 10.000 € |
| Los fondos ganan por un supuesto fiscal | Los supuestos se escriben y se prueban con un caso a mano (traspaso sin IRPF y coste fiscal heredado) |
| La regla de los 10.000 € de IBKR no está verificada | Sensibilidad con la liquidez remunerada desde el primer euro |

## 8. Tests

- Casos a mano: compra bimestral y trimestral, umbral de 600 €, clase monetaria, traspaso sin IRPF con coste heredado, contador de ventas por tope.
- Regresión: con frecuencia mensual, igual que el 1.3.
- No-lookahead de las variables nuevas.
- Guardia del preregistro: el script se niega a ejecutar sin él en git.
- Regla de elección con casos inventados, incluido el umbral del 0,3 %.

## 9. Lo que necesito que decidas

1. ¿Apruebas este plan?
2. ¿Incluyo los fondos traspasables como alternativa que compite (§5)? Recomiendo que sí: la decisión final seguiría siendo tuya.
3. ¿Busco ya los datos públicos del §4 (ETF monetario, fondos, oro en fondo, tarifa escalonada)? Recomiendo que sí: sin ellos B y C no se pueden adoptar.
