# Límites exteriores con 8PSG (desde 2020-04): simulador frente a motor — 2026-12-03

Generado por `scripts/validacion_topes_8psg.py` (familia `validacion_motor`), preregistrado en `docs/plan_hito_1_4.md` §6.1. Mezcla moderada 30 / 35 / 15 / 20 (España dentro de la renta variable global), oro con 8PSG, 2020-04-01 a 2026-11-30, 100 € + 250 €/mes, política de aportaciones con banda. Tolerancias del hito 1.2: CAGR < 0,25 pp, caída mensual < 2 pp, IRPF < 1 % del patrimonio final.

**Resultado: PASA.**

| Tipo | Variante | CAGR motor | CAGR simulador | Dif. (pp) | Caída mensual motor | Caída simulador | Dif. (pp) | IRPF motor | IRPF simulador | Resultado |
|---|---|---|---|---|---|---|---|---|---|---|
| validación | fracciones_con_limites | 4,77 % | 4,86 % | +0.088 | -7,81 % | -8,08 % | -0.27 | 56 € | 65 € | pasa |
| validación | titulos_enteros_con_limites | 4,93 % | 4,86 % | -0.066 | -7,91 % | -8,08 % | -0.17 | 34 € | 65 € | pasa |
| información | fracciones_sin_limites | 4,89 % | 5,21 % | +0.322 | -8,21 % | -7,79 % | +0.42 | 0 € | 0 € | — |
| información | titulos_enteros_sin_limites | 4,88 % | 5,21 % | +0.331 | -7,91 % | -7,79 % | +0.12 | 1 € | 0 € | — |

## Notas

1. **Pasa con 8PSG** en el caso que se valida (con límites): diferencia de CAGR de +0,09 pp con fracciones y −0,07 pp con títulos enteros; caída dentro de 0,3 pp. Repite el resultado de 2010-2026 con 4GLD (`2026-12-03_validacion_topes.md`): el cambio de instrumento no altera la validación.
2. **El caso informativo sin límites queda fuera de la tolerancia** (+0,32 / +0,33 pp de CAGR). No es lo que se valida, pero lo declaro. La ventana es corta (6 años y 8 meses) y empieza con 100 €: como en la validación diferencial (2011), las primeras compras de una cartera pequeña pesan mucho en la TWR. En 2010-2026 el mismo caso cumplía (−0,07 / −0,16 pp).
3. **Coste real de 8PSG:** de 2020-04 a 2026-11 quedó 0,42 pp/año por debajo del oro al contado en EUR (4GLD: 0,29 pp/año). El TER menor (0,12 % frente a 0,30 %) no se ve en los datos, aunque con 80 meses el error de esa medida ronda ±1,2 pp/año. El empalme mantiene el 0,30 % anual antes de 2020-04.
