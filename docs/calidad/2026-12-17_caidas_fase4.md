# Preregistro 4.9: vender tras una caída fuerte frente a mantener (2026-12-17)

Hipótesis del titular, preregistrada en `config/preregistro_4_9.yaml` (commit 75dfc8b) antes de medir. Una sola ejecución.

**Resultado: NO se cumple: H0 se mantiene, el sistema sigue igual.**

Variante elegida en el descubrimiento: **x5_k20**. Ensayos de la familia registrados: 4.

## Descubrimiento: SP500 1928-01-03 a 1987-12-31, liquidez 0 %

| Brazo | CAGR | Volatilidad | Sharpe | Caída máxima | Tiempo fuera | Disparos |
|---|---|---|---|---|---|---|
| mantener | +4.52% | 19.6% | 0.324 | 86.2% | 0.0% | 0 |
| x5_k20 | +4.41% | 16.9% | 0.340 | 80.1% | 4.5% | 34 |
| x5_k60 | +2.82% | 15.2% | 0.260 | 89.4% | 9.5% | 24 |
| x7_k20 | +4.06% | 18.2% | 0.310 | 87.2% | 2.0% | 15 |
| x7_k60 | +3.22% | 17.1% | 0.271 | 89.1% | 5.5% | 14 |

## Validación (decide): STOXX600_NETO 1992-01-01 a 2026-11-30, liquidez en euros

| Brazo | CAGR | Volatilidad | Sharpe | Caída máxima | Tiempo fuera | Disparos |
|---|---|---|---|---|---|---|
| mantener | +8.24% | 17.5% | 0.409 | 58.7% | 0.0% | 0 |
| x5_k20 | +8.51% | 16.2% | 0.445 | 60.0% | 2.5% | 11 |
| x5_k60 | +7.49% | 15.4% | 0.399 | 56.2% | 6.7% | 10 |
| x7_k20 | +8.08% | 16.9% | 0.410 | 57.9% | 0.7% | 3 |
| x7_k60 | +7.98% | 16.5% | 0.410 | 57.9% | 2.0% | 3 |

## Publicación (no decide): SP500_TR 1988-01-05 a 2026-11-30, liquidez 0 %

| Brazo | CAGR | Volatilidad | Sharpe | Caída máxima | Tiempo fuera | Disparos |
|---|---|---|---|---|---|---|
| mantener | +11.31% | 17.9% | 0.690 | 55.3% | 0.0% | 0 |
| x5_k20 | +11.55% | 16.2% | 0.758 | 49.9% | 2.4% | 12 |
| x5_k60 | +9.50% | 15.4% | 0.668 | 51.0% | 6.7% | 11 |
| x7_k20 | +11.93% | 16.9% | 0.753 | 48.4% | 0.6% | 3 |
| x7_k60 | +11.88% | 16.4% | 0.766 | 47.4% | 1.2% | 2 |

## Criterio (validación, variante elegida)

- Sharpe regla 0.445 frente a mantener 0.409; p bootstrap estacionario = 0.2629
- Deflated Sharpe de la diferencia (4 ensayos) = 0.379
- CAGR regla +8.51% frente a mantener +8.24%

- Sharpe mayor con p < 0,05: NO
- Deflated Sharpe de la diferencia > 0,95: NO
- CAGR no peor en más de 0,5 puntos: sí

## Límites de la prueba

- Sin IRPF: vender realiza plusvalías; en una cuenta real la regla saldría peor que aquí.
- Solo la parte de renta variable (≈ 30 % de la cartera); el efecto en la cartera es ≈ 0,3 veces el de la tabla.
- Ejecución al cierre del día siguiente con 15 pb por lado; con datos diarios no se puede probar una reacción dentro de la sesión.
- El descubrimiento usa índice de precio sin dividendos y liquidez 0 %; la publicación, liquidez 0 % (en contra de la regla). Solo decide la validación en euros.

## Lectura (después de ver el resultado; no cambia el veredicto)

- La variante elegida mejora un poco en la validación (Sharpe 0,445 frente a 0,409, +0,27 puntos de CAGR), pero
  la diferencia **no es distinguible del azar** (p = 0,26; Deflated Sharpe 0,38). Su caída máxima incluso empeora
  (60,0 % frente a 58,7 %): salir tras el primer golpe no evitó lo peor de 2008 ni de 2020.
- Con IRPF, cada salida realizaría plusvalías: la pequeña ventaja antes de impuestos probablemente desaparecería.
- En la parte de renta variable (≈ 30 % de la cartera), el efecto en la cartera sería ≈ +0,08 puntos al año, sin
  significación.
- No se buscan otros umbrales ni plazos (regla de parada): sería pescar en los datos.

## Nota de procedimiento

Antes de la ejecución registrada se hizo una prueba de humo (`--humo`, sin registro) que ya mostró el resultado. El
código no se tocó después: se subió tal cual (commit siguiente a 75dfc8b) y la ejecución oficial, determinista, dio
lo mismo. En adelante, la prueba de humo de un preregistro no debe imprimir el veredicto.
