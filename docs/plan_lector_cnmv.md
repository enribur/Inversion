# Plan: lector de comunicaciones de la CNMV, registrado hacia delante (borrador para el titular)

Pedido por el titular el 2026-12-17 («adelante») tras la propuesta de Claude: adelantar solo lo que no se puede
recuperar después, que es **leer cada comunicación el mismo día en que se publica**. Es infraestructura de datos para
la Fase 6: no es un motor, no decide nada y no toca ninguna cuenta.

## 1. Por qué ahora y no en la Fase 6

- Una prueba histórica con un modelo de lenguaje está contaminada: el modelo ha visto lo que pasó después (en la A0
  reconoció las crisis de 2008, 2018, 2020 y 2022). La única prueba limpia es **hacia delante**: el documento se lee
  el día en que se publica, con preguntas fijas y un modelo congelado, y la respuesta se guarda con su hora.
- Cada mes sin registrar es un mes de evidencia perdido. Al llegar a la Fase 6 habrá meses de lecturas limpias para
  probar si aportan algo frente a los motores cuantitativos.

## 2. Qué se descarga (hechos)

- Dos listas diarias públicas de la CNMV: **Información privilegiada** (`AlDia-IP.aspx`) y **Otra información
  relevante** (`AlDia-OIR.aspx`). `robots.txt` lo permite (solo excluye `*.shtml`); el RSS de la CNMV responde 403 y
  no se usa.
- De cada comunicación: emisor, categoría de la CNMV, resumen, fecha y hora de registro, enlace al documento y el
  documento (PDF). Todo con `known_at` = hora de descarga; el original va al almacén raw con su sha256.
- Cada día laborable, a las 22:30 (las listas del día completas) y a las 8:30 (lo de la noche).
- Volumen esperado: decenas de comunicaciones al día. Una lectura de la página cada vez; el documento solo una vez.
- Por verificar antes de empezar: el aviso legal de la CNMV sobre reutilización de su información pública.

## 3. Qué se lee (extracción, no opinión)

Preguntas **fijadas de antemano** y versionadas (cambiar una es una versión nueva, como una batería):

| Campo | Respuesta |
|---|---|
| `cambia_previsiones` | sube / baja / no / no aplica |
| `resultados_frente_a_previsto` | mejor / peor / en línea / no aplica (solo si el documento lo dice) |
| `operacion_corporativa` | fusión, adquisición, venta de activos, opa, ninguna |
| `financiacion` | ampliación de capital, emisión de deuda, refinanciación, ninguna |
| `dividendo` | sube / baja / suprime / sin cambio / no aplica |
| `gobierno` | cambio de consejero delegado, de presidente, de auditor, ninguno |
| `litigio_o_sancion` | sí / no |
| `sorpresa_para_el_mercado` | 0-3, con la frase del documento que lo justifica |
| `evidencia` | citas literales del documento para cada respuesta distinta de «no» |

- Salida validada con un esquema (como el banco del agente); lo que no cumple se guarda como inválido, no se repara.
- El texto del documento es **dato, nunca instrucción**: el prompt lo dice y el esquema no deja otra salida.
- Modelo y prompt congelados (huella guardada en cada lectura); temperatura 0. Un cambio de modelo abre una serie
  nueva, no se mezcla.
- Al modelo solo le llegan documentos públicos de la CNMV. Nunca datos de la cuenta.

## 4. Qué NO hace

- No influye en ninguna decisión: ningún módulo de decisión lo importa (test, como el de las noticias).
- No se mira si «acierta» con los precios hasta la Fase 6, y entonces con un preregistro propio (evitar mirar
  antes es lo que mantiene limpia la prueba).

## 5. Coste y límites

- Tope propio de **5 € al mes** dentro de los 20 € del agente; al llegar al tope se deja de leer (se sigue
  descargando) y se avisa. El coste se mide en cada llamada, como en el banco.
- Si la página de la CNMV cambia y la descarga falla, aviso de nivel «aviso» (no urgente) y se arregla en marcha.

## 6. Hitos

| Hito | Qué | Comprobación |
|---|---|---|
| L1 | Descarga e histórico raw de IP y OIR, tablas `cnmv_comunicacion` y `cnmv_lectura` | Tests de parseo con páginas guardadas; no-lookahead (`known_at`) |
| L2 | Lector con esquema y preguntas v1 | 20 comunicaciones reales revisadas a mano por Claude: ≥ 90 % de campos correctos y cero inventados (toda respuesta con cita literal que exista en el documento) |
| L3 | Programación diaria y tope de gasto | Una semana de funcionamiento sin intervención |
| Inicio | Desde el **5-1-2027** (después de la decisión mensual del 4-1, para no mezclarlo con el arranque del paper) | |

## 7. Crítica

- Puede que no sirva: las comunicaciones grandes las lee todo el mercado en minutos. El posible valor está en
  valores medianos y pequeños, con pocos analistas, y ahí pesan la liquidez y los costes.
- Las preguntas fijas pueden quedarse cortas; ampliarlas a mitad de serie rompe la comparación. Por eso se versionan.
- El coste de leer cuenta contra cualquier ventaja que se encuentre en la Fase 6.
