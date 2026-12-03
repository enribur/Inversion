# Plan del hito 1.4: tu forma de invertir (revisión 2, aprobada; ejecutado el 2026-12-03)

**Punto de partida.** El perfil es el moderado, con la mezcla 30 % renta variable / 35 % bonos / 15 % oro / 20 % liquidez (`docs/calidad/2026-12-03_asignacion_rev3.md`), decidida por ti de forma provisional el 2026-12-03. Los pesos **no se tocan** en este hito. Se decide **cómo** se compra y se mantiene, **con qué instrumentos reales**, y se vuelve a comprobar que todo eso sigue cumpliendo el −25 %.

**Principio de validación (tu petición: «la mejor solución, la validada»).** Toda regla que influya en la decisión debe reproducirla el **motor diario**, que es el código independiente con precios reales que ejecutará el paper trading. La forma de validarla es la del hito 1.2: diferencia de CAGR < 0,25 pp y de caída máxima < 2 pp. Lo que el motor no pueda reproducir con datos reales se presenta como información y no se adopta. Implementar las reglas en el motor no es un sobrecoste: se necesitan igualmente para la Fase 2 en adelante.

## 1. Fallos encontrados al revisar la revisión 1

| # | Fallo | Gravedad | Arreglo |
|---|---|---|---|
| 1 | **El oro de la cartera (4GLD, Xetra-Gold) no se puede comprar en España.** No tiene KID en español y la CNMV pidió a los intermediarios que dejen de venderlo a particulares ([OCU, 2024-10](https://www.ocu.org/inversiones/invertir/etf/articulos/2024/10/xetra-gold-etc-fondo-vetado)). | Alta | Cambiar a un ETC de oro físico con KID en español (§2), cargar su historia y validar en el motor con él. Comprobar el KID en español de los otros tres instrumentos. |
| 2 | **La venta por tope del simulador nunca se validó.** El motor no la tiene, y las validaciones del 1.2 y de los recorridos se hicieron con los topes desactivados. En la mezcla elegida (el oro en su tope) le cuesta unos 150 € de patrimonio mediano a 10 años, un 0,4 % (comprobación de depuración, 2026-12-03). | Media | Añadir al motor la misma regla de topes (por clase y de grupo), que el Risk Engine necesita de todos modos, y validar el simulador con la mezcla moderada real de 2010 a 2026. |
| 3 | **La regla de tope genera ventas diminutas** (por ejemplo, 15,1 % → 15 %) que pagan 3 € de comisión mínima. | Media | Se mide. Si el coste supera el umbral (§6), te propongo opciones. Cualquier tolerancia sobre el tope toca `config/risk_limits.yaml` y exige tu confirmación. |
| 4 | **Dije que el ETF monetario «paga comisión en cada compra».** Con la política de una sola orden por aportación, el monetario sustituye a otra compra: no añade órdenes. | Baja | Corregido: el coste extra es solo el spread y el TER. |
| 5 | **Proponía revisar las ventas por banda y por tope solo en los meses de compra.** Eso retrasa el control del riesgo. | Media | Las ventas se revisan cada mes. Solo las compras esperan. |
| 6 | **El umbral de 600 € era arbitrario,** y la compra cada N meses no existía en el motor. | Media | El motor ya tiene `min_order_eur` (por debajo, acumula liquidez): es la regla del umbral, y se puede validar. Rejilla de umbrales 0 (mensual), 500, 750, 1.000 y 1.500 €, con las dos tarifas. Cálculo previo: con 3 € por orden, el óptimo está en torno a 750-1.000 €; con la escalonada, en compras más frecuentes. |
| 7 | **El umbral del 0,3 % contradecía la precisión validada** (0,25 pp/año de CAGR en el 1.2, que a 10 años es más que el 0,3 % del patrimonio). | Media | Validación diferencial: el motor debe reproducir la **diferencia** entre variantes en 2010-2026. El umbral será el mayor entre el 0,3 % y dos veces el error diferencial medido, fijado antes de comparar. |
| 8 | **Tarifa escalonada mal modelada.** El mínimo de 1,25 € sí está en la [página de IBKR Ireland](https://www.interactivebrokers.ie/en/pricing/commissions-stocks-europe.php). Además hay tasas de bolsa de unos 0,15-0,20 € por orden en Xetra ([fuente secundaria](https://www.eupersonalfinance.eu/articles/ibkr-tiered-vs-fixed)), que el modelo trata como un porcentaje. Para Madrid, nuestra configuración dice que no existe tarifa escalonada y una fuente secundaria dice que sí. | Media | Modelar la tasa fija por orden, verificar Madrid y convertir la tarifa en una **decisión tuya** (es un ajuste de la cuenta): 3 € frente a unos 1,45 € por orden es probablemente la palanca más barata. |
| 9 | **Fondos: faltaba la comisión de custodia de la plataforma** y la pregunta de si existe un fondo indexado del IBEX. | Baja | Añadido a los datos que se buscan (§4). |
| 10 | **«La liquidez mínima es efectivo» lo presenté como regla de CLAUDE.md.** Es interpretación mía: CLAUDE.md solo dice «liquidez mínima configurable siempre». | Baja | Lo mantengo como supuesto prudente y declarado. Puedes cambiarlo. |

**Comprobado y correcto:**
- IBKR no paga intereses por los primeros 10.000 € de efectivo y paga el índice de referencia menos 0,5 % por encima. Con un patrimonio inferior a 100.000 € el tipo es menor, pero la fórmula exacta no está publicada; nuestra prorrata no está verificada, así que hay sensibilidad ([IBKR](https://www.interactivebrokers.ie/en/index.php?f=1595)).
- El ETF monetario de referencia (Xtrackers EUR Overnight Rate Swap, XEON, LU0290358497) acumula, sigue el €STR + 8,5 pb y tiene un TER del 0,10 % ([Deutsche Börse](https://live.deutsche-boerse.com/en/etf/xtrackers-ii-eur-overnight-rate-swap-ucits-etf-1c)).
- No hay fondos UCITS de oro físico: las normas UCITS no permiten concentrarse en una sola materia prima. El oro solo es posible con un ETC ([Invesco](https://www.invesco.com/es/es/productos-de-inversion/etfs/por-que-invertir-en-oro.html)).

## 2. Instrumentos (dato previo a todo lo demás)

| Clase | Hoy | Problema | Candidatos (sin elegir hasta tener los datos) |
|---|---|---|---|
| Oro | 4GLD (Xetra-Gold), coste ≈ 0,30 % | Sin KID en español | Invesco Physical Gold (IE00B579F325, TER 0,12 %), WisdomTree Physical Swiss Gold (JE00B588CD74, TER 0,15 %), según OCU. Hay que verificar el KID en español a fecha de hoy, la cotización en EUR en Xetra y la historia de precios |
| Liquidez por encima del mínimo | Efectivo en IBKR (0 % por debajo de 10.000 €) | No rinde | XEON (TER 0,10 %) |
| Renta variable, bonos, España | EUNL, SXRP, LYXIB | Falta comprobar su KID en español | Los mismos, si lo tienen |

**Regla:** un instrumento sin KID en español verificado no entra en el sistema.

## 3. Qué se decide

| # | Decisión | Opciones |
|---|---|---|
| A | Tarifa de IBKR | Fija (3 €) o escalonada (≈ 1,25 € + tasas). La eliges tú con el resultado |
| B | Cuándo comprar | Umbral de compra de 0, 500, 750, 1.000 o 1.500 € (`min_order_eur` del motor) |
| C | Liquidez por encima del 5 % | Efectivo en IBKR o ETF monetario |
| D | Ventas por tope | Se miden; opciones solo si cuestan más que el umbral |
| E | ETFs o fondos traspasables | Con tu permiso: fondos para renta variable y bonos, y el oro como ETC en IBKR (dos plataformas). No se pueden validar en el motor sin historias de valor liquidativo, así que son información salvo que se consigan esos datos |
| F | España | Información para tu decisión trimestral: coste de mantener un 3 % con este patrimonio |

## 4. Datos que hay que conseguir (públicos, sin ningún dato tuyo)

1. KID en español y cotización en EUR de los candidatos de oro, de XEON y de los tres ETFs actuales: emisor, CNMV y la lista de productos de IBKR.
2. Historia diaria de precios del ETC de oro elegido y de XEON, del mismo proveedor que el resto, con fecha de conocimiento (`known_at`).
3. Tarifa escalonada: tasas de Xetra por orden y si existe en Madrid (IBKR).
4. Fondos traspasables, si se aprueban: TER, custodia de la plataforma, mínimos, si hay fondo del IBEX y si hay historias de valor liquidativo.

Todo va a `config/costes.yaml` con `verificado` y la fecha de consulta. Sin dato verificado, la opción no se adopta.

## 5. Cambios en el código (con tests de casos a mano)

- **Motor:**
  - venta por tope de clase y de grupo, igual que en el simulador (con test de equivalencia);
  - tasa fija por orden en la tarifa;
  - clase monetaria con precio real (XEON).
- **Simulador:**
  - umbral de compra idéntico a `min_order_eur`, con las ventas revisadas cada mes;
  - clase monetaria;
  - contador de ventas por tope y de su coste.
- **Regresión:** con umbral 0, tope desactivado y los instrumentos de antes, resultados idénticos a los del 1.3.
- **No-lookahead** de las variables nuevas, incluida la historia del nuevo ETC (`known_at`).

## 6. Validación (antes de comparar nada)

1. **Simulador frente a motor con la mezcla moderada real** (2010-10 a 2026-11, nuevos instrumentos, topes activados): diferencia de CAGR < 0,25 pp y de caída diaria < 2 pp. Si falla, paro y te lo cuento.
2. **Validación diferencial.** Para 3 o 4 variantes representativas (umbral 0 frente a 1.000 €, efectivo frente a monetario, fija frente a escalonada), la diferencia de CAGR entre variantes en el simulador frente a la del motor. El error medido fija el umbral de adopción (fallo 7).
3. **Sensibilidades de lo no verificado:** prorrata de intereses, tasas de la escalonada, spread del ETC nuevo.

### 6.2 bis. Revisión 3 de la validación diferencial (2026-12-03, aprobada por el titular)

**Por qué.** La validación diferencial con una sola historia (`docs/calidad/2026-12-03_validacion_diferencial.md`) dio un error del 2,53 % con el umbral de compra, así que el umbral de adopción quedó en el 5,06 %. El diagnóstico muestra ruido de trayectoria, no un error de código: el umbral cambia en cascada qué se compra y cuándo salta el límite del oro, y una sola historia no distingue efectos menores del 1 %. Esta revisión se escribe y se sube **antes** de ejecutarla. El resultado anterior queda publicado y cuenta como ensayo.

**Regla.**
- **Ventanas:** 10 años (120 meses, el horizonte de los recorridos del hito 1.3), empezando el día 1 de cada mes desde 2010-10 hasta 2016-12, el último inicio con 10 años completos hasta 2026-11. Son 75 ventanas (corregido antes de ejecutar: el primer texto decía 2016-11 y 74, un error de cuenta), muy solapadas: no son independientes, y se declara.
- **Variantes:** las cinco de la primera ejecución (actual, umbral de 1.000 €, monetario, escalonada, escalonada con umbral de 500 €), más el umbral de 500 € con la tarifa fija, para ver la forma de la curva. Todas con los límites activados, fracciones, 100 € iniciales + 250 €/mes y la mezcla moderada.
- **Medida:** en cada ventana, Δ = patrimonio final de la variante / patrimonio final de la actual − 1, en el motor y en el simulador. **Error diferencial** de una variante = |media de Δ del simulador − media de Δ del motor| sobre las 75 ventanas. Se publican también la mediana y la dispersión (percentiles 10 y 90) de los dos lados y la correlación entre ventanas.
- **Umbral de adopción** = el mayor entre el 0,3 % y dos veces el mayor error diferencial (la regla del fallo 7, sin cambios).
- **Tolerancia absoluta del hito 1.2,** por variante: mediana sobre las ventanas de |diferencia de CAGR| < 0,25 pp y de |diferencia de caída mensual| < 2 pp. Sustituye a la comprobación con una sola historia, que en carteras pequeñas depende de una o dos compras del primer año.
- **Si alguna variante no cumple la tolerancia absoluta,** se excluye de los ensayos y se declara. Si el umbral sale por encima del 2 %, paro y se lo planteo al titular antes de los ensayos.

## 7. Preregistro y elección

- **Familia `fase1_operativa`** (`seleccion: true`) y `config/preregistro_1_4.yaml`, en un commit anterior al primer ensayo, después de la validación del §6.
- **Variantes:** tarifa (2) × umbral (5) × liquidez (2) = 20.
- **Condiciones** (costes definitivos, comisión mínima incluida):
  - probabilidad de superar el −25 % ≤ 5 % en el peor de los cuatro casos;
  - crisis reales dentro del límite;
  - sintético publicado con la regla de reserva.
- **Elección:** el mayor patrimonio mediano neto de IRPF latente en las tres primas.
  - Si no supera a la opción actual (mensual, efectivo en IBKR, tarifa fija) por el umbral validado, se queda la actual.
  - La tarifa la decides tú viendo el resultado, porque es un ajuste de tu cuenta.
- **Recomprobación** de la mezcla moderada con todo lo elegido. Si incumple el −25 %, se declara y te lo planteo (plan 1.3, §3).

## 8. Riesgos y sesgos

| Riesgo | Cómo se trata |
|---|---|
| Elegir por ruido | Mismas trayectorias para todas las variantes, umbral validado y preferencia por la opción actual |
| Datos de fondos, ETCs o tarifas desfasados | Fuentes oficiales con fecha y KID en español verificado; sin datos, abstención |
| El ETC nuevo tiene menos historia que 4GLD | La rentabilidad de la clase sigue siendo el oro al contado (desde 1971); el instrumento solo cambia costes y recorridos recientes. Se declara el periodo con el ETC real |
| Comprar con menos frecuencia deja dinero parado | Se mide; con el monetario rinde |
| Optimizar la mezcla con los costes nuevos | Fuera de este hito. Si los costes cambian mucho la clasificación del 1.3, te lo planteo como revisión declarada |

## 9. Lo que necesito que decidas

1. ¿Apruebas este plan (revisión 2)?
2. ¿Incluyo los fondos traspasables como información (no validables en el motor salvo que haya historias de valor liquidativo)?
3. ¿Busco los datos del §4? Sin ellos no se puede avanzar: el oro actual no es comprable.

## 10. Resultado (2026-12-03)

- Validaciones: límites (`docs/calidad/2026-12-03_validacion_topes.md` y `_validacion_topes_8psg.md`), diferencial con 75 ventanas (`_validacion_diferencial_ventanas.md`; umbral de adopción 0,53 %).
- Ensayos: `docs/calidad/2026-12-03_operativa.md` (20 ensayos, familia `fase1_operativa`).
- **Decisión del titular:** umbral de compra de 500 € + 15 % en XEON (la elegida por la regla) y tarifa fija. Recogida en `docs/plan_fase1.md`, decisión 10.
- Pendiente antes de dinero real: KID en español de los cinco instrumentos en IBKR. Fondos traspasables: no evaluados (faltan historias de valor liquidativo); siguen como información pendiente.
