# Plan del hito 1.5: modelo de riesgo y backtest del VaR/ES (revisión 1, pendiente de aprobación)

**Para qué sirve.** Es la puerta 2 de la Fase 1 (`docs/plan_fase1.md` §0): un modelo de riesgo diario de la cartera total, validado con un backtest del VaR/ES (Kupiec y Christoffersen) de 2010 a 2026. Será la base del Risk Engine de la Fase 2, que podrá vetar operaciones. En `docs/diseno.md` §6.3, el ES 97,5 % diario es un límite **duro**. No elige la cartera ni cambia nada de lo decidido.

## 1. Cartera que se mide

- **Principal:** la mezcla moderada con la forma de invertir decidida (decisión 10), con pesos objetivo reequilibrados cada día. Es la forma estándar de validar un modelo de riesgo: separa el modelo de la deriva de los pesos.
  - Renta variable global: EUNL, 27 %.
  - España: LYXIB, 3 %, con dividendos reinvertidos.
  - Bonos: SXRP, 35 %.
  - Oro: 15 %.
  - Monetario: XEON, 15 %.
  - Efectivo: 5 %, rentabilidad 0.
- **Oro:** 4GLD en todo el periodo, porque es la historia más larga. Desde 2020-04 se repite con 8PSG, como información.
- **Secundaria (información):** la cartera real del motor diario con la política del titular, con la deriva de pesos, las aportaciones y el umbral de 500 €. Comprueba que el modelo también funciona con los pesos que se tendrán de verdad.
- **Periodo:** previsiones de 2010-10 a 2026-11, unas 4.100 sesiones. Las ventanas de estimación usan datos desde 2009-11; donde no alcancen, la previsión espera a tener la ventana completa y se declara.

## 2. Modelos candidatos (parámetros fijados de antemano, de la literatura; nada se ajusta con estos datos)

| Modelo | Qué es | Parámetros |
|---|---|---|
| A. Histórico | Simulación histórica sobre las rentabilidades de la cartera | Ventana de 500 sesiones |
| B. EWMA normal | Covarianza EWMA (RiskMetrics) y VaR/ES paramétricos normales | λ = 0,94 |
| C. Histórico filtrado (FHS) | Rentabilidades de cada activo divididas por su volatilidad EWMA, remuestreadas de forma conjunta (conserva las correlaciones) y escaladas a la volatilidad de hoy | λ = 0,94, ventana de 500 sesiones |
| D. Contracción y dos ventanas | Covarianza de Ledoit-Wolf con una ventana corta (63 sesiones) y otra larga (750); se usa la mayor varianza de las dos. Recoge que la correlación entre bonos y acciones cambia de signo (§6 del plan de la fase) | 63 / 750 sesiones |
| E. Combinado | El mayor de C y B en cada día: es la propuesta de `docs/diseno.md` §6.2 («FHS + paramétrico») | — |

- **Niveles:** VaR 97,5 % y 99 %, y ES 97,5 %, a un día.
- **Punto en el tiempo:** la previsión para la sesión t+1 usa solo cierres hasta t, publicados al cierre de t (`known_at`).

## 3. Tests (preregistrados)

- **VaR:**
  - Kupiec: proporción de excepciones, en las dos colas. Un modelo demasiado prudente también falla.
  - Christoffersen: independencia de las excepciones y cobertura condicional.
  - Nivel de significación: 5 %.
- **ES:** test de los residuos de las excepciones de McNeil y Frey, con bootstrap: deben tener media cero. El Z2 de Acerbi y Székely se publica como información.
- **Información** (no decide):
  - semáforo de Basilea con el VaR 99 % por años;
  - las mismas pruebas en dos mitades (2010-2017 y 2018-2026);
  - comportamiento en las crisis de 2020-03 y 2022;
  - pruebas por instrumento.

## 4. Regla de elección (antes de ejecutar)

- **Adopción:** se adopta el primer modelo, en el orden E, C, B, D, A, que pase todos los tests en la cartera principal (VaR 97,5 %, VaR 99 % y ES 97,5 %).
- **Por qué ese orden:** E y C son los que propone el diseño. B y D son más sencillos. A es el control.
- **Si ninguno pasa,** la puerta 2 no se supera. Lo declaro y te propongo qué cambiar, como una revisión declarada que cuenta como ensayo.
- **Por qué no elijo el que dé menos riesgo:** sería un incentivo a subestimarlo.
- **Registro:** familia `fase1_riesgo` (`seleccion: true`) y `config/preregistro_1_5.yaml` en un commit anterior a la primera ejecución. Cada modelo y nivel cuenta como ensayo.

## 5. Límite de ES (decisión tuya, no automática)

- **Qué hace el informe:** publica la distribución del ES 97,5 % diario de la cartera en 2010-2026 y su relación con las caídas.
- **Qué te propongo:** un valor para el límite duro de `docs/diseno.md` §6.3, con su justificación.
- **Quién lo cambia:** `config/risk_limits.yaml` solo cambia con tu confirmación.

## 6. Código (con tests de casos a mano)

- **`src/inversion/risk/`:**
  - `covariance.py`: EWMA y Ledoit-Wolf con dos ventanas. Test frente a scikit-learn.
  - `var_es.py`: los cinco modelos.
  - `backtests.py`: Kupiec, Christoffersen y McNeil-Frey. Test con valores conocidos de la chi cuadrado y series fabricadas.
- **Test de no-lookahead por variable:** cambiar los datos posteriores a t no cambia la previsión de t.
- **Test del FHS:** con volatilidad constante, reproduce la simulación histórica.
- **`scripts/riesgo_fase1.py`:** escribe `docs/calidad/<fecha>_riesgo.md` y registra en MLflow.

## 7. Riesgos y sesgos

| Riesgo | Cómo se trata |
|---|---|
| Ajustar el modelo a los datos del test | Parámetros fijos de la literatura y regla preregistrada; mitades como información |
| Demasiados tests (5 modelos × 3 medidas) | Todos se publican y se registran; la regla elige por orden fijo, no por el mejor p-valor |
| Las colas reales son más gordas que las del modelo | Por eso el ES y el FHS; además, los escenarios de estrés y los límites exteriores son independientes del modelo |
| Pocas excepciones al 99 % (≈ 41 esperadas) | Se declara la potencia del test; el 97,5 % da ≈ 103 |
| Historia de 16 años con dos crisis (2020 y 2022) | Se declara; los escenarios de 1973-74, 2000-03 y 2007-09 siguen en el simulador |
| Cartera reequilibrada a diario frente a cartera real | La real se mide como información |

## 8. Lo que necesito que decidas

1. ¿Apruebas este plan?
2. La liquidez mínima (§1): ver la comprobación de errores. Según lo que decidas, la cartera que se mide tiene el 5 % en efectivo o en XEON.
