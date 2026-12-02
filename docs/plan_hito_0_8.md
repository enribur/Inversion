# Plan del hito 0.8: estrategias de referencia y revisión de la puerta de la Fase 0

Estado: **propuesto, pendiente del titular** (2026-12-02). Alcance: `plan_fase0.md` §8 y puerta §0 punto 4.
Estas estrategias **validan el instrumento, no buscan ventaja**: no se optimizan y un resultado excepcional se trata
como sospecha de error.

## 1. Preregistro (antes de la primera ejecución)

En MLflow, experimento `fase0_referencia`, una entrada por estrategia con: definición, pesos, frecuencia, universo,
periodo, costes, y las comprobaciones esperadas (§4). Después no se cambian; cualquier cambio es un intento nuevo y
cuenta para el Deflated Sharpe.

| Estrategia | Definición | Rebalanceo |
|---|---|---|
| 60/40 | 60 % renta variable global, 40 % bonos euro 3-7 | Mensual |
| Cartera permanente | 25 % renta variable, 25 % bonos largos, 25 % oro, 25 % liquidez | Anual |
| Paridad de riesgo simple | Pesos ∝ 1/volatilidad de 12 meses de renta variable, bonos y oro | Mensual |
| Tendencia por clases | Cada clase se mantiene si su rentabilidad de 12 meses supera a la liquidez; si no, liquidez | Mensual |

## 2. Dos pruebas

- **Historia larga (mensual)**: clases empalmadas (`config/empalmes.yaml`) como pseudo-instrumentos mensuales,
  marcados como empalmados, desde 1972 (renta variable y bonos) y desde el inicio de cada serie para el resto. Costes
  supuestos por clase; sin IRPF (la escala anterior a 2015 es un supuesto).
- **Periodo con ETFs reales (diario)**: instrumentos de los empalmes (EUNL, SXRP, IBGS, 4GLD, LYXIB) desde que
  existen todos; caso base del titular (100 € + 250 €/mes) y capital grande sin aportaciones; antes y después del
  IRPF; costes ×1 y ×2.

## 3. Cálculo independiente

Para cada estrategia sin costes, la rentabilidad mensual calculada aparte con pandas a partir de las series de índices
(sin pasar por el motor). Tolerancia: CAGR < 0,1 pp/año de diferencia en la historia larga.

## 4. Comprobaciones de comportamiento (escritas antes de ver resultados)

- 60/40 cae con fuerza en 2022 (bonos y acciones a la vez) y en 2008 menos que la renta variable sola.
- Cartera permanente: caídas máximas claramente menores que el 60/40; sufre en 2013 (oro) y 2022 (bonos).
- Tendencia: protege en caídas largas (2001-2002, 2008) y pierde en giros rápidos (2020).
- Resultados con y sin periodos empalmados, costes ×1 y ×2, antes y después de impuestos.

## 5. Decisiones del titular

1. **Bonos largos** para la cartera permanente: los empalmes solo tienen 1-3 y 3-7 años. Propuesta: añadir el plazo
   de 10 años de la curva cupón cero del Bundesbank y del BCE (misma fuente, un cambio de configuración) y un ETF de
   bonos euro largos como instrumento. Alternativa: usar 3-7, que cambia el comportamiento conocido de la estrategia.
2. **Liquidez antes de 1999**: no hay €STR/EONIA. Propuesta: tipo de las letras alemanas de Macrohistory JST (anual,
   repartido por meses) marcado como supuesto.
3. **Revisión de la puerta**: el informe final se presenta al titular, que decide si la Fase 0 está cerrada.
