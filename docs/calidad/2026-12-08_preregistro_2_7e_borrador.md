# Borrador del preregistro 2.7e: sexta ejecución de la puerta de la Fase 2

**Estado: APROBADO por el titular el 2026-12-09 («adelante»), con el calendario adelantado; registrado en `config/preregistro_2_7e.yaml`.** (Revisión 2.) La revisión 2
incorpora la comisión real del paper y dos decisiones del titular del 2026-12-09: enrutador SMART
con la puerta medida a 3,75 € y la ejecución después del simulacro. El preregistro 2.7d exige un preregistro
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
- **Comisión real (paper, 2026-12-09):** el envío directo a la bolsa del sistema cuesta **4 € por
  orden**; con el enrutador SMART de IBKR, **3 € en Madrid y 3–3,75 € en XETRA** según el centro
  (consultas what-if, que no crean órdenes; las 5 compras del simulacro lo confirman en el
  extracto). La puerta se midió con 3 € (`costes.yaml`, `ibkr_fija`).

## Cambios declarados (no son de política de asignación)

1. `operativa.liquidez_minima_siempre: true` en `config/sistema_fase1.yaml`.
2. Calendario de bolsas en la frescura (D2), ya en el código.
3. **Enrutado SMART** (decisión del titular, 2026-12-09): el adaptador envía cada orden a SMART con
   la bolsa del sistema como principal (XETRA/IBIS2 o Madrid/BM), con la misma limitada del día, el
   mismo collar y la misma referencia. Lo que no cambia: contrato por ISIN, tabla de ticks de la
   bolsa principal, solo EUR. Tests del adaptador; comprobación en paper con consultas what-if y
   con las primeras órdenes reales de la subcuenta.
4. **Comisión mínima 3,75 €** (el peor caso de SMART en XETRA) en `config/costes.yaml`,
   `ibkr_fija.min_eur`: 3,00 → 3,75. Prudente: en Madrid se pagan 3 €. Así lo que mide la puerta es
   lo que planifica el sistema en producción.

La mezcla, la escalera, las bandas y los límites no cambian.

## Variantes (una sola ejecución registrada en `fase2_implementacion`)

| Variante | Ejecución | Deslizamiento | Papel |
|---|---|---|---|
| A | cierre de la sesión siguiente (como la quinta) | 2 pb | **veredicto** |
| B | cierre | 10 pb | **veredicto** (robustez) |
| C | cierre | 20 pb | se publica |
| D | apertura de la sesión siguiente, en el gemelo y en el motor | 2 pb | se publica |

Todas con la comisión mínima de 3,75 € (cambio 4). Se publica además, solo como referencia, A con
3 € (la tarifa de la quinta ejecución), para separar el efecto de la comisión del de los demás
cambios.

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

- **Decidido por el titular (2026-12-09): después del simulacro.** La configuración está montada en
  Dagster y los cambios 1 y 4 entran en producción en cuanto se editan. Orden:
  1. hasta «simulacro_fin» (previsto el 16-12): implementar el enrutado SMART, las variantes y el
     suelo de liquidez en el motor de la puerta, con tests, sin desplegar;
  2. tras «simulacro_fin»: volver a marcar «API solo lectura» si procede, desplegar el código
     (tanda B incluida), editar `config/sistema_fase1.yaml` y `config/costes.yaml`, comprobar SMART
     con consultas what-if;
  3. lanzar la ejecución con el árbol limpio, antes del 24-12.

## DSR

No aplica: es una corrección de la ejecución, no una selección (`seleccion: false`). Cuenta como
ensayo de la familia y se publica el número de ejecuciones sobre el mismo recorrido (seis).
