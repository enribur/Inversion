# Límites exteriores: simulador frente a motor — 2026-12-03

Generado por `scripts/validacion_topes.py` (familia `validacion_motor`), preregistrado en `docs/plan_hito_1_4.md` §6.1. Mezcla moderada 30 / 35 / 15 / 20 (España dentro de la renta variable global), 2010-10-01 a 2026-11-30, 100 € + 250 €/mes, política de aportaciones con banda. Tolerancias del hito 1.2: CAGR < 0,25 pp, caída mensual < 2 pp, IRPF < 1 % del patrimonio final.

**Resultado: PASA.**

| Tipo | Variante | CAGR motor | CAGR simulador | Dif. (pp) | Caída mensual motor | Caída simulador | Dif. (pp) | IRPF motor | IRPF simulador | Resultado |
|---|---|---|---|---|---|---|---|---|---|---|
| validación | fracciones_con_limites | 4,95 % | 4,90 % | -0.057 | -8,05 % | -7,91 % | +0.14 | 385 € | 395 € | pasa |
| validación | titulos_enteros_con_limites | 5,03 % | 4,90 % | -0.135 | -7,84 % | -7,91 % | -0.07 | 475 € | 395 € | pasa |
| información | fracciones_sin_limites | 5,20 % | 5,12 % | -0.073 | -7,80 % | -7,75 % | +0.05 | 14 € | 13 € | — |
| información | titulos_enteros_sin_limites | 5,28 % | 5,12 % | -0.158 | -7,57 % | -7,75 % | -0.17 | 15 € | 13 € | — |

## Notas

1. **Pasa a la primera ejecución registrada**, con holgura: diferencia de CAGR de −0,06 pp con fracciones y −0,14 pp con títulos enteros, frente a una tolerancia de 0,25 pp; caída dentro de 0,15 pp. La regla de límites del simulador queda validada. Hasta ahora nunca se había contrastado: el motor no la tenía, y las validaciones del hito 1.2 y de los recorridos se hicieron sin límites.
2. **Los límites cuestan dinero en la historia real.** En el motor, con fracciones, la CAGR pasa del 5,20 % sin límites al 4,95 % con ellos (−0,25 pp al año), el IRPF pagado de 14 € a 385 € y la caída mensual de −7,80 % a −8,05 %. La causa es el oro: con un objetivo del 15 % igual a su límite, cada subida obliga a vender oro y comprar renta variable, y en 2010-2026 el oro subió mucho. Con rentabilidades declaradas y sin tendencia (bootstrap desmediado), el coste estimado era menor: unos 150 € a 10 años, un 0,4 % del patrimonio mediano. Este dato pesa en la decisión D del plan (§3), que se planteará con el resto de resultados del hito.
3. **Con títulos enteros, el IRPF del motor es mayor (475 € frente a 395 €)**: al redondear las ventas se realizan plusvalías en otras fechas. Está dentro de la tolerancia (< 1 % del patrimonio final).
4. **España no se valida aquí,** como en el hito 1.2: el simulador trata su dividendo como un rendimiento fijo y el motor usa los dividendos reales. Va en la renta variable global.
5. **Oro con la historia de 4GLD,** que no se puede comprar en España (`docs/fuentes/instrumentos_1_4.md`). La regla que se valida no depende del instrumento. El cambio a 8PSG se comprueba en el paso de instrumentos del hito.
