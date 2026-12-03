# Forma de invertir de la mezcla moderada (hito 1.4) — 2026-12-03

Generado por `scripts/operativa_fase1.py` (familia `fase1_operativa`, 20 ensayos registrados) con `config/preregistro_1_4.yaml` (commit 291d95f). Mezcla 30 / 35 / 15 / 20 (España, el 10 % de la renta variable), 10000 trayectorias de 120 meses, €STR 2,44 %. Umbral de adopción: 0,53 % del patrimonio (validado). 15 min.

## Elección

- **ibkr_fija:**  `fija_umbral500_monetario`.
- **ibkr_escalonada:**  `escalonada_umbral500_monetario`.

**Tarifa (decisión del titular):** la elegida con la escalonada frente a la elegida con la fija: prima 2,0 %: +0,33 %, prima 3,5 %: +0,28 %, prima 5,0 %: +0,31 %. No supera el umbral en las tres primas. Las tasas de bolsa de la escalonada (0,20 € por orden) no están verificadas.

## Las 20 variantes

Patrimonio mediano neto de IRPF latente (prima central, semilla 1) y mejora frente a la opción actual de su tarifa en cada prima y con la semilla 2. P = peor probabilidad de superar el −25 % (submuestra × bloque × prima × semilla).

| Variante | Patrimonio | Prima 2 % | Prima 3,5 % | Prima 5 % | Semilla 2 | P | Peor crisis real | Sintético | Costes p50 | IRPF p50 | Resultado |
|---|---|---|---|---|---|---|---|---|---|---|---|
| fija_umbral0_efectivo | 34.633 € | +0,00 % | +0,00 % | +0,00 % | +0,00 % | 3,2 % | -18,4 % | -27,0 % | 450 € | 72 € | actual |
| fija_umbral0_monetario | 35.133 € | +1,46 % | +1,44 % | +1,45 % | +1,49 % | 2,4 % | -16,4 % | -26,6 % | 472 € | 77 € |  |
| fija_umbral500_efectivo | 34.800 € | +0,56 % | +0,48 % | +0,45 % | +0,55 % | 2,6 % | -18,3 % | -26,8 % | 204 € | 79 € | no supera a la actual por el umbral en todas las primas |
| fija_umbral500_monetario | 35.315 € | +1,96 % | +1,97 % | +1,89 % | +1,97 % | 2,0 % | -15,9 % | -26,1 % | 249 € | 90 € | **elegida** |
| fija_umbral750_efectivo | 34.781 € | +0,50 % | +0,43 % | +0,36 % | +0,52 % | 2,3 % | -18,7 % | -26,3 % | 173 € | 86 € | no supera a la actual por el umbral en todas las primas |
| fija_umbral750_monetario | 35.268 € | +1,89 % | +1,83 % | +1,84 % | +1,89 % | 1,9 % | -16,0 % | -26,0 % | 221 € | 101 € |  |
| fija_umbral1000_efectivo | 34.750 € | +0,37 % | +0,34 % | +0,22 % | +0,35 % | 2,1 % | -18,3 % | -26,8 % | 152 € | 98 € | no supera a la actual por el umbral en todas las primas |
| fija_umbral1000_monetario | 35.217 € | +1,75 % | +1,69 % | +1,70 % | +1,85 % | 1,7 % | -16,4 % | -26,5 % | 203 € | 115 € |  |
| fija_umbral1500_efectivo | 34.587 € | -0,02 % | -0,13 % | -0,28 % | -0,06 % | 1,6 % | -17,6 % | -25,6 % | 134 € | 115 € | no supera a la actual por el umbral en todas las primas |
| fija_umbral1500_monetario | 35.051 € | +1,35 % | +1,21 % | +1,08 % | +1,34 % | 1,4 % | -16,1 % | -25,3 % | 187 € | 147 € |  |
| escalonada_umbral0_efectivo | 34.847 € | +0,00 % | +0,00 % | +0,00 % | +0,00 % | 3,3 % | -18,4 % | -27,0 % | 236 € | 78 € | actual |
| escalonada_umbral0_monetario | 35.366 € | +1,54 % | +1,49 % | +1,49 % | +1,52 % | 2,5 % | -16,4 % | -26,6 % | 247 € | 85 € |  |
| escalonada_umbral500_efectivo | 34.893 € | +0,22 % | +0,13 % | +0,11 % | +0,20 % | 2,6 % | -18,4 % | -26,8 % | 113 € | 83 € | no supera a la actual por el umbral en todas las primas |
| escalonada_umbral500_monetario | 35.416 € | +1,68 % | +1,63 % | +1,61 % | +1,71 % | 2,1 % | -15,9 % | -26,1 % | 138 € | 95 € | **elegida** |
| escalonada_umbral750_efectivo | 34.848 € | +0,11 % | +0,00 % | +0,02 % | +0,16 % | 2,4 % | -18,7 % | -26,3 % | 98 € | 89 € | no supera a la actual por el umbral en todas las primas |
| escalonada_umbral750_monetario | 35.380 € | +1,53 % | +1,53 % | +1,51 % | +1,56 % | 2,0 % | -16,0 % | -26,0 % | 125 € | 106 € |  |
| escalonada_umbral1000_efectivo | 34.815 € | -0,04 % | -0,09 % | -0,19 % | -0,03 % | 2,2 % | -18,3 % | -26,8 % | 89 € | 102 € | no supera a la actual por el umbral en todas las primas |
| escalonada_umbral1000_monetario | 35.316 € | +1,44 % | +1,35 % | +1,36 % | +1,47 % | 1,8 % | -16,4 % | -26,5 % | 119 € | 121 € |  |
| escalonada_umbral1500_efectivo | 34.628 € | -0,47 % | -0,63 % | -0,73 % | -0,48 % | 1,7 % | -17,6 % | -25,6 % | 83 € | 118 € | no supera a la actual por el umbral en todas las primas |
| escalonada_umbral1500_monetario | 35.119 € | +0,92 % | +0,78 % | +0,67 % | +0,93 % | 1,4 % | -16,1 % | -25,3 % | 114 € | 153 € |  |

## Sensibilidades de lo no verificado (prima central)

| Tarifa | Supuesto | Elegida | Actual | Mejora |
|---|---|---|---|---|
| ibkr_fija | intereses sin prorrata | 35.315 € | 34.633 € | +1,97 % |
| ibkr_fija | spread del oro × 2 | 35.310 € | 34.631 € | +1,96 % |
| ibkr_escalonada | tasa escalonada 0,10 € | 35.422 € | 34.861 € | +1,61 % |
| ibkr_escalonada | tasa escalonada 0,40 € | 35.403 € | 34.816 € | +1,69 % |
| ibkr_escalonada | intereses sin prorrata | 35.416 € | 34.847 € | +1,63 % |
| ibkr_escalonada | spread del oro × 2 | 35.414 € | 34.841 € | +1,64 % |

## Sobreajuste

Serie histórica real 1972-2026 de las 20 variantes (exceso sobre la liquidez): mejor Sharpe 0,130 (fija_umbral1500_monetario); ensayos 20 (efectivos 10); PSR 0,999; DSR 0,998 (con ensayos efectivos 0,998). La elección no usa el Sharpe: se publica para el registro de la familia.

## Notas

- El simulador sobrestima el efecto del umbral de compra en unos 0,27 pp (validación con ventanas); el umbral de adopción lo cubre.

- **Resultado de la regla preregistrada:** con las dos tarifas gana el **umbral de compra de 500 € con el 15 % en el monetario**: +1,97 % de patrimonio mediano a 10 años con la fija (unos 680 €) y +1,63 % con la escalonada. Supera el umbral en las tres primas y con la segunda semilla. Las seis sensibilidades no cambian el resultado (+1,6 % a +2,0 %).
- **Crítica: casi toda la mejora viene del monetario, no del umbral.** Monetario solo: +1,45 %. El umbral de 500 € añade un 0,52 % con la fija (35.315 € frente a 35.133 €), por debajo del umbral de adopción (0,53 %). Y la validación con ventanas mostró que el simulador sobrestima el efecto del umbral en unos 0,27 pp: descontado, el umbral aporta ≈ 0,25 %. La regla compara cada variante con la actual, no con la más sencilla que ya la supera, así que elige la combinación. Lo que está validado con holgura es el monetario. La alternativa prudente (mensual + monetario) cuesta como mucho ≈ 0,5 % (≈ 180 € a 10 años), dentro del error.
- **Por qué rinde el monetario:** IBKR no paga intereses por el efectivo por debajo de 10.000 €, y XEON rinde el €STR − 0,10 % (hoy ≈ 2,3 %). Supuesto: el €STR declarado (2,44 %) se mantiene 10 años. Si los tipos volvieran a ser negativos, como en 2015-2021, XEON perdería ≈ 0,5 % al año sobre el 15 % (≈ −0,08 % al año en la cartera). También mejora un poco las crisis reales (peor −15,9 % frente a −18,4 %), porque en 1973-74 los tipos eran altos.
- **Tarifa:** la escalonada gana un +0,3 % con las elegidas (no llega al umbral), porque con el umbral de compra hay menos órdenes. Con compra mensual la diferencia es mayor (+0,6 % entre las actuales). Sus tasas de bolsa no están verificadas: entre 0,10 € y 0,40 € por orden el resultado no cambia.
- **Recomprobación de la mezcla moderada con los instrumentos nuevos (8PSG, XEON) y la forma elegida:** probabilidad de superar el −25 % del 2,0 % (≤ 5 %); crisis reales dentro del límite (peor −15,9 %); sintético −26,1 %, publicado con la regla de reserva del 1.3 (en el 1.3 era −26,5 %). Sigue cumpliendo.
- **Sobreajuste:** 20 ensayos, 10 efectivos. Las variantes apenas difieren en la serie histórica: el DSR no discrimina entre ellas y la elección no usa el Sharpe.
