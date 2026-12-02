# Plan del hito 1.1 — Datos de la Fase 1 (APROBADO)

**Estado:** aprobado por el titular el 2026-12-02, con las dos correcciones de §6.
**Referencia:** `docs/plan_fase1.md` §1, §2.2 y §7.

## 1. Oro desde 1968: fixing de Fráncfort del Bundesbank

**Problema:** la serie actual (XAUUSD de EODHD) empieza en diciembre de 1979, en el máximo histórico del oro. Le falta la década de 1970, en la que el oro fue la mejor cobertura frente a la inflación. De agosto de 1971 a diciembre de 1979 multiplicó su precio en DM por 6,5.

**Fuente encontrada:** Bundesbank, serie `BBEX3.D.XAU.DEM.EA.AC.C01`.
- Fixing diario de la Bolsa de Fráncfort, en DM por kilo de oro fino (999,9).
- Del 18-06-1968 al 31-12-1998.
- Es una fuente que ya usamos, con la misma API y las mismas condiciones de uso (gratuita, citando la fuente).
- Las fuentes de Londres no sirven: el LBMA retiró su histórico en 2025 por licencia, y el Pink Sheet del Banco Mundial da medias mensuales, que suavizan la volatilidad.

**Contraste ya hecho (1980-1998, 228 meses):**

| Prueba | Resultado |
|---|---|
| Nivel en DM/kg frente a XAUUSD × DM/USD × 32,1507 | Desviación mediana del 0,22 % (p95: 3,8 %) |
| Volatilidad anual | 18,2 % frente a 18,4 % |
| Diferencia media de rentabilidad anual | −0,19 pp (máxima: 4,95 pp) |
| Correlación mensual | 0,86 |

La correlación no es mayor porque al lado de XAUUSD el tipo de cambio anterior a 1999 es una **media mensual**. El ruido viene de ahí, no de la serie del Bundesbank.

**Propuesta de empalme del oro:**
1. **1971-08 a 1998-12:** Fráncfort en DM, pasado a EUR al cambio fijo de 1,95583. Empieza en agosto de 1971, cuando se cerró la ventanilla del oro de Nixon. Antes, el precio de mercado convivía con el precio oficial fijo de 35 $/onza. Los datos de 1968-1971 se cargan, pero no se usan.
2. **1999-01 en adelante:** XAUUSD × EURUSD diario, como hasta ahora.
3. **Ventaja añadida:** de 1980 a 1998 el oro deja de depender de la media mensual del tipo de cambio. Sale una volatilidad en EUR más fiel, y se corrige el sesgo que la auditoría documentó para esos años.
4. **Naturaleza:** `hecho`, porque es un precio negociado. Se marca `pit_aproximado`, como las demás series históricas del Bundesbank, con `known_at` = día del fixing + 5 días a las 23:59 de Fráncfort. Es una cota prudente, en la línea de la regla mensual que ya usamos (fin de mes + 5 días). Para una serie que termina en 1998, el retraso no afecta a ninguna decisión.

**Consecuencia declarada:** cambia la historia larga del informe 0.8 para el oro y las carteras que lo llevan. Se regenera el informe con un apartado "antes y después" y se ejecuta dentro de la familia `fase0_referencia`, que es la suya.

**Riesgo de sesgo que hay que vigilar:** los años setenta fueron excepcionales para el oro: inflación alta y salida del patrón oro. Añadirlos corrige un sesgo a la baja, pero puede introducir uno al alza. Por eso:
- **el oro sigue fijo en el 10 % por regla**, también con estos datos;
- los datos nuevos solo sirven para medir el riesgo y el comportamiento en los escenarios de estrés, no para subir su peso.

## 2. España dentro de la renta variable

**Situación:** España no se optimiza (la fija el titular: 10 % de la renta variable, banda 0-15 %). Su empalme actual:
- desde 2011-10: IBEX con dividendos;
- de 1991 a 2011: IBEX de precio más un dividendo **supuesto** del 3 % anual;
- antes de 1991: nada mensual. JST da España anual desde 1900, pero en datos anuales no sirve para las caídas.

**Propuesta:**
- En la simulación, la renta variable = 90 % global + 10 % España, desde 1991-09. **Antes de 1991, solo global**, declarado. Con un 4 % del patrimonio, el efecto en el riesgo total es pequeño. La sensibilidad al 0 % y al 15 % del plan lo acota.
- **No** se busca otra fuente para España antes de 1991. Sería trabajo con poco efecto, y la regla del proyecto es no ampliar sin datos fiables.
- **Comprobación pendiente:** el supuesto del 3 % de dividendo de 1991-2011 se contrasta con el periodo con datos (2011-2026). Si el dividendo real medio difiere en más de 1 pp, se declara y se usa el real medio como supuesto, sin ajustar año a año.

## 3. Comprobación de las clases

Antes de construir el simulador, para cada clase (renta variable global, España, bonos, oro, liquidez):
- meses sin dato y su tratamiento;
- naturaleza de cada tramo (`hecho` o `estimacion`);
- fecha desde la que hay dato diario y desde la que hay dato mensual;
- escenarios de estrés de §2.2 cubiertos por cada clase: 1973-1974 queda cubierto en el oro solo con la serie nueva.

Sale en `docs/calidad/` como una tabla por clase.

## 4. Tests

- **Adaptador:** fichero sintético del Bundesbank (sin datos licenciados en git). Conversión de DM por kilo a EUR por kilo, días sin dato (`.`) que no se cargan y fin de la serie en 1998.
- **Empalme:** el tramo del Bundesbank termina en 1998-12 y el de XAUUSD empieza en 1999-01, sin mes duplicado ni hueco. Rentabilidad de 1998-12 a 1999-01 calculada entre las dos fuentes y en la misma unidad.
- **No-lookahead:** el oro empalmado a una fecha no cambia si se envenenan los datos posteriores.
- **Integración:** carga, idempotencia y recarga desde raw.

## 5. Fuera de este hito

- Bonos ligados a la inflación: sin datos fiables.
- Tendencia: sigue fuera.
- Simulador: es el hito 1.2.

## 6. Correcciones aprobadas (revisión crítica antes de programar)

1. **Los años 70 del oro no pueden colarse en la elección por el escenario de estrés.** El escenario 1973-1974 se calcula dos veces, con el oro real y con el oro rindiendo como la liquidez. Manda el peor de los dos. Se fija en el preregistro del hito 1.3. El bootstrap no lo necesita, porque le quita la media a las rentabilidades.
2. **Antes de 1999 el oro y la renta variable tienen distinta calidad de tipo de cambio** (diario fijo frente a media mensual). Eso subestima un poco su correlación. El riesgo se mide también solo con 1999-2026 y manda el peor resultado; esta regla del plan de la fase se aplica explícitamente aquí.

**Comprobación añadida:** la correlación de 0,86 se debe al tipo de cambio en media mensual. Con datos de 1999-2026, usar la media mensual en lugar del cambio exacto ya baja la correlación del mismo oro a 0,91.

## 7. Ejecución (2026-12-02)

- **Oro:** 7.622 sesiones cargadas (1968-06-18 a 1998-12-31). Empalme: Fráncfort de 1971-08 a 1998-12, XAUUSD de 1999-01 a 2008-01 y 4GLD desde 2008-02. Sin huecos. Un aviso de salto (23-01-1980), que es real.
- **España:** el dividendo implícito real de 2011-2026 fue del 4,34 %, más de 1 pp sobre el 3 % supuesto. Por la regla de §2, el supuesto pasa al 4,3 %.
- **Clases:** `docs/calidad/2026-12-02_clases_fase1.md`.
- **Informe 0.8:** regenerado. La comparación antes y después del oro está en sus notas (§5).

