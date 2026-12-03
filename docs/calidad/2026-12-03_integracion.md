# Hito 1.6: integración del sistema congelado de la Fase 1 — 2026-12-03

Preregistro `config/preregistro_1_6.yaml` (commit `e39ab4a948`); sistema `config/sistema_fase1.yaml`; datos `as_of=2026-12-03T13:02:06.416409+00:00` (los del 1.5b v4); huella `7c4bc9809111d639…`. Tiempo: 7.8 min. Ensayos en `fase1_puerta`: 78.

## 1. Reproducción del 1.5b v4

✔ Idéntico: peor probabilidad 0,02 % y patrimonio mediano 35.432 € (informe: 0,02 % y 35.432 €).

## 2. ¿Cumple el sistema completo el −25 %?

- ✔ peor probabilidad ≤ 5 %
- ✔ crisis reales dentro del −25 %
- ✔ sintético dentro del −25 %

| Escenario | Caída diaria máxima del TWR |
|---|---|
| 1973-74 | -11,5 % |
| 1973-74 (oro = liquidez) | -14,9 % |
| 2000-03 | -12,6 % |
| 2007-09 | -12,6 % |
| 2022 | -8,0 % |
| sintético (RV −55 %, bonos −15 % en 18 meses) | -21,7 % |

**Sensibilidades** (todas con la regla; se marcan las que pasan del límite):

| Sensibilidad | Peor probabilidad | Peor crisis |
|---|---|---|
| España 0 % de la RV | 0,02 % | -21,8 % |
| España 15 % de la RV | 0,01 % | -21,7 % |
| comisión mínima en el riesgo | 0,02 % | — |
| P con margen fijo del 1.2 | 3,04 % | — |
| P con caída mensual sin margen | 0,00 % | — |

**Coste y encierro cuando la regla actúa** (prima central, semilla 1):

| Bloque | Actúa en | Patrimonio vs sin regla p50 / p10 | Meses bajo el escalón 0 p50 / p90 / máx | Escalón máx. p50 / p90 |
|---|---|---|---|---|
| 12-24 | 20,3 % | -0,3 % / -2,0 % | 7 / 35 / 102 | 2 / 7 |
| 36 | 21,2 % | -0,2 % / -1,6 % | 4 / 22 / 97 | 1 / 4 |

## 3. Motor: 75 arranques escalonados hasta 2026-11-30

✔ Ninguna trayectoria peor que −25 %. Caída máxima diaria: peor -13,6 %, mediana -12,7 %. TWR anual: p10 4,50 %, mediana 4,89 %, p90 5,32 %. Cambios de escalón en total: 0.

## 4. Control de implementación simulador-motor (límite de control 17 %, no es la regla)

| | TWR motor | TWR simulador | Caída mensual motor | Caída simulador | Cambios (motor) |
|---|---|---|---|---|---|
| sin regla | 5,01 % | 4,97 % | -7,8 % | -7,5 % | 0 |
| con regla | 4,59 % | 4,63 % | -7,9 % | -8,2 % | 8 |

✔ Efecto de la regla, simulador menos motor: 0,09 pp de TWR anual (tolerancia 0,25) y -0,59 pp de caída (tolerancia 2).

