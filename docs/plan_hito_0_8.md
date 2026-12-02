# Plan del hito 0.8: estrategias de referencia y revisión de la puerta de la Fase 0

Estado: **ejecutado** (2026-12-02); pendiente de la revisión de la puerta por el titular. Aprobado con "Adelante". Alcance: `plan_fase0.md`
§8 y puerta §0 punto 4. Estas estrategias **validan el instrumento, no buscan ventaja**: no se optimizan y un
resultado excepcional se trata como sospecha de error.

## 1. Preregistro (antes de la primera ejecución)

MLflow, experimento `fase0_referencia` (separado de los experimentos de selección): definición, universo, fechas,
estimadores y comprobaciones (§5) de cada estrategia. Después no se cambian; un cambio es un intento nuevo.

| Estrategia | Definición | Rebalanceo | Historia larga desde |
|---|---|---|---|
| 60/40 | 60 % renta variable global, 40 % bonos euro 3-7 | Mensual | 1972-10 |
| Cartera permanente (variante con bonos medios) | 25 % renta variable, 25 % bonos 3-7, 25 % oro, 25 % liquidez | Anual | 1980-01 (oro) |
| Paridad de riesgo simple | Pesos ∝ 1/volatilidad de renta variable, bonos y oro (36 meses en la historia larga; 252 sesiones en el periodo diario) | Mensual | 1983-01 |
| Tendencia por clases | Renta variable, bonos y oro: cada una se mantiene si su rentabilidad de 12 meses supera a la liquidez; si no, liquidez. **Sin** la clase de seguimiento de tendencia (sería tendencia dos veces) | Mensual | 1981-01 |

## 2. Dónde se ejecuta cada prueba

- **Historia larga (mensual), solo cálculo vectorizado** con pandas y convenciones explícitas (decisión con el dato
  del mes, sin datos posteriores). **No pasa por el motor diario**: con barras mensuales, "ejecutar en la sesión
  siguiente" sería un mes de retraso y cambiaría las estrategias. Sirve para las comprobaciones de comportamiento.
- **Periodo con ETFs reales (diario), por el motor**, desde que existen todos los instrumentos:
  - **Validación**: capital grande, política de rebalanceo completo (la de "solo aportaciones" nunca vende: la
    cartera permanente no se rebalancearía y la tendencia no podría salir). Sin y con costes.
  - **Caso del titular** (100 € + 250 €/mes, solo aportaciones), costes ×1 y ×2, antes y después del IRPF:
    informativo, no forma parte de la puerta.

## 3. Comprobaciones de la puerta

1. **Motor frente a cálculo independiente**: en el periodo diario, la misma estrategia sin costes con el motor y con
   pandas; CAGR < 0,1 pp/año.
2. **Datos frente a cifras publicadas**: rentabilidad anual de cada clase empalmada frente a la publicada por el
   proveedor del índice (MSCI World en EUR, oro en EUR del World Gold Council, índice de bonos), con las diferencias
   explicadas (dividendos netos o brutos, divisa, aproximación cupón cero). Es lo que pide "a partir de los índices
   oficiales": el punto 1 comprueba el motor, no los datos.
3. Comportamiento (§5).

## 4. Datos necesarios

- **Liquidez antes de 1999**: tipo mensual del mercado monetario de Frankfurt del Bundesbank (misma fuente que la
  curva, con `known_at` por regla de publicación), convertido a rentabilidad mensual y marcado como supuesto (no es
  un tipo invertible por un particular). **No** Macrohistory JST: su `known_at` es 2024-07-10 (versión publicada), así
  que una decisión de 1985 no puede verlo sin falsear la fecha, y es anual. Si la serie no se encuentra o no se
  puede verificar, la historia larga de la cartera permanente y de la tendencia empieza en 1999.
- **Bonos largos**: no se añaden en la Fase 0. Elegir la duración es una decisión de cartera de la Fase 1, y un
  plazo de 10 años sin un ETF con historia solapada sería un empalme sin validar dentro de la puerta.

## 5. Comprobaciones de comportamiento (escritas antes de ver resultados, medibles)

Se calculan con las mismas series y se comparan con sus componentes, no con recuerdos de lo que pasó:
- 60/40: caída máxima menor que la de la renta variable sola en 2000-2003 y 2007-2009; en 2022, pérdida en las dos
  patas a la vez.
- Cartera permanente: volatilidad y caída máxima menores que las del 60/40 en todo el periodo común.
- Paridad de riesgo: peso medio de bonos mayor que el de renta variable.
- Tendencia: en 2008, exposición media a renta variable menor que en 2006; caída máxima menor que la de una
  cartera de pesos iguales con las mismas clases.

Se informa también: con y sin periodos empalmados, costes ×1 y ×2, antes y después de impuestos.

## 6. Revisión de la puerta

El informe final se presenta al titular, que decide si la Fase 0 está cerrada.

## 7. Resultado

Informe: `docs/calidad/2026-12-02_referencia.md`. Motor frente a cálculo independiente: las cuatro estrategias
cumplen (diferencia máxima 0,062 pp/año). Las ocho comprobaciones de comportamiento cumplen. Bonos frente a la
ficha oficial: ±0,17 pp; renta variable frente a MSCI: ±1,6 pp en años sueltos, explicado como desfase horario
(sin comprobar con datos diarios); oro: un solo año publicado. Aclaración de la ventana diaria (un año natural y
volatilidad realizada) hecha antes de ver rentabilidades, documentada en el informe.

### Auditoría (2026-12-02)

La auditoría de la Fase 0 encontró que el test de no-lookahead de la tendencia era vacío y que el cálculo
independiente compartía código con el motor y no tenía potencia para detectar un lookahead de un día. Ambos
corregidos; tras rehacerlos, motor e independiente deciden los mismos pesos en las 589 decisiones. El empalme de
bonos ignoraba el rodamiento por la curva: la historia larga sube 0,2-0,5 pp de CAGR. Detalle en
`docs/calidad/2026-12-02_auditoria.md`; informe regenerado en `docs/calidad/2026-12-02_referencia.md`.
