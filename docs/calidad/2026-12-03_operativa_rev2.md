# Revisión 2 del hito 1.4: toda la liquidez en XEON — 2026-12-03

Generado por `scripts/operativa_fase1_rev2.py` (familia `fase1_operativa`, 21 ensayos) con `config/preregistro_1_4.yaml` versión 2 (commit 5febcdd). Corrección para cumplir `config/risk_limits.yaml` (liquidez mínima «siempre invertida en letras o monetarios»): tarifa fija, umbral de 500 €, 20 % en XEON y sin efectivo mínimo.

**Resultado: se adopta** (regla: cumplir las condiciones de riesgo de la versión 1).

| Prima | Elegida (15 % XEON + 5 % efectivo) | Corregida (20 % XEON) | Diferencia |
|---|---|---|---|
| 2,0 % | 34.615 € | 34.758 € | +0,41 % |
| 3,5 % | 35.315 € | 35.459 € | +0,41 % |
| 5,0 % | 36.004 € | 36.159 € | +0,43 % |
| 3,5 %, semilla 2 | 35.259 € | 35.422 € | +0,46 % |

Riesgo de la corregida: peor probabilidad de superar el −25 % 1,9 % (elegida 2,0 %); peor crisis real −14,9 %; sintético −26,2 %. Costes p50 285 €, IRPF p50 90 €.

