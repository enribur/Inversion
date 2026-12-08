# Borrador del preregistro 2.7e: sexta ejecución de la puerta de la Fase 2

**Estado: BORRADOR, pendiente de aprobación del titular.** El preregistro 2.7d exige un preregistro
aprobado para cualquier sexta ejecución. Al aprobarse, pasa a `config/preregistro_2_7e.yaml` con su
commit, antes de implementar las variantes y de medir.

## Motivo

- **B1:** la puerta se validó con ejecución al cierre y 2 pb de deslizamiento «de subasta de
  cierre». IBKR no admite la LOC por la API: se opera con la limitada del día a las 11:00, que el
  backtest no ha medido.
- **Cambios desde la quinta ejecución** que afectan a lo que mide la puerta:
  - D2: la frescura de los precios usa el calendario publicado de cada bolsa (commit `efe01a9`);
  - O4: liquidez mínima siempre (commit `0acdda6`, `operativa.liquidez_minima_siempre`). Medido en
    36 meses desde 7 inicios: 0 vetos, 0 fines de mes por debajo del 5 %, TWR anual entre −0,07 y
    +0,26 pp frente al actual.

## Cambios declarados (no son de política de asignación)

1. `operativa.liquidez_minima_siempre: true` en `config/sistema_fase1.yaml`.
2. Calendario de bolsas en la frescura (D2), ya en el código.

La mezcla, la escalera, las bandas, los límites y la tarifa no cambian.

## Variantes (una sola ejecución registrada en `fase2_implementacion`)

| Variante | Ejecución | Deslizamiento | Papel |
|---|---|---|---|
| A | cierre de la sesión siguiente (como la quinta) | 2 pb | **veredicto** |
| B | cierre | 10 pb | **veredicto** (robustez) |
| C | cierre | 20 pb | se publica |
| D | apertura de la sesión siguiente, en el gemelo y en el motor | 2 pb | se publica |

- En D se publica la parte de días con apertura igual al cierre por ETF (en 2010-2026: SXRP 25 %,
  XEON 8 %, EUNL 6 %, 4GLD 2 %). Para SXRP la apertura no aproxima las 11:00, y por eso D no decide.
- El deslizamiento se cambia solo dentro de la ejecución: `config/costes.yaml` no cambia.

## Criterio

- Los cuatro criterios de `config/preregistro_fase2.yaml` (fidelidad, control de la regla, coste
  frente al benchmark, límites), sin cambiar ninguna tolerancia, en A y en B.
- Los límites ya fallaron en la quinta ejecución (2 violaciones de la política validada, aceptadas
  con salvedad por el titular). Si vuelven a fallar solo por esas mismas causas, se publica así y
  la puerta queda «aceptada por el titular», no superada (B3).

## Regla de parada

- Es la última ejecución de la puerta de la Fase 2.
- Si A o B fallan por otra causa, se informa y decide el titular. **No se cambia la política para
  rescatarla.**
- La medida real de la ejecución a las 11:00 es el paper: el deslizamiento frente al precio en el
  momento del envío (§7.5) se mide en el 2.6.

## Cuándo

- La configuración está montada en Dagster: el cambio 1 entra en producción en cuanto se edita.
  Por eso se edita después de «simulacro_fin», junto con el despliegue (antes del 24-12), y la
  ejecución se lanza después, con el árbol limpio.
- La alternativa es lanzarla antes del fin del simulacro, con la opción activada solo dentro del
  script. Se declara si se elige.

## DSR

No aplica: es una corrección de la ejecución, no una selección (`seleccion: false`). Cuenta como
ensayo de la familia y se publica el número de ejecuciones sobre el mismo recorrido (seis).
