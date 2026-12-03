# Alta en Interactive Brokers: respuestas preparadas

Guía para que el titular abra la cuenta. **Los datos personales los introduce solo el titular**
(DNI, domicilio, teléfono, ingresos, patrimonio, contraseña, preguntas de seguridad): no se
escriben aquí, ni en el chat, ni en git. Los nombres de las pantallas pueden variar; si una pregunta
no encaja con lo que aparece aquí, se responde con la verdad y se anota para revisarla.

## 1. Tipo de cuenta

| Pregunta | Respuesta | Por qué |
|---|---|---|
| Entidad | Interactive Brokers Ireland (te la asignan al ser residente en España) | Regulación y protección de la UE |
| Tipo de titular | Individual | IRPF individual |
| Tipo de cuenta | **Efectivo (*cash*), no margen** | Sin deuda ni ventas en descubierto (diseno.md; regla de supervivencia) |
| Divisa base | **EUR** | Toda la contabilidad y el IRPF van en euros |
| Residencia fiscal | España | Tu residencia real |

## 2. Permisos de negociación

| Producto | Permiso |
|---|---|
| Acciones / ETFs, **Europa** (Xetra, BME, Euronext, LSE) | **Sí** |
| Acciones / ETFs, EE. UU. | No hace falta: la renta variable de EE. UU. va en ETFs UCITS (EUNL) |
| Opciones, futuros, forex, CFDs, warrants, bonos sueltos, fondos | **No** |
| Margen, préstamo de valores (*Stock Yield Enhancement*) | **No** |

Los ETPs de cripto (bloque discrecional, máximo 10 %) se negocian como valores europeos. Si IBKR
pide un permiso aparte para ETPs/ETNs, se activa solo cuando decidas usar ese bloque.

## 3. Objetivos y experiencia

| Pregunta | Respuesta |
|---|---|
| Objetivo de inversión | Crecimiento a largo plazo / preservación del capital con crecimiento |
| Horizonte | Largo plazo (años) |
| Tolerancia al riesgo | Moderada (perfil 30/35/15/20) |
| Experiencia, conocimientos, ingresos y patrimonio | **Con la verdad.** Un perfil prudente no limita los ETFs que usa el sistema |
| Origen de los fondos | Ahorro del salario, o el que corresponda |

## 4. Fiscalidad y documentos

- **W-8BEN** (no residente en EE. UU.): aceptarlo; reduce la retención sobre los dividendos de EE. UU.
- IBKR no retiene IRPF español: lo calcula el sistema (FIFO y regla de los dos meses) y lo declaras tú.
- Para la verificación hace falta una foto del DNI y un justificante de domicilio.

## 5. Seguridad

- Doble factor con la app **IBKR Key**. Nunca se comparte el código ni la contraseña con nadie,
  tampoco con Claude.
- Usuario y contraseña en tu gestor de contraseñas, no en este repositorio.

## 6. Cuando la cuenta esté aprobada

1. **Tarifa fija (*Fixed*)** en *Configuración → Cuenta → Tarifas* (decisión del hito 1.4).
2. Activar la **cuenta paper trading**: el sistema opera solo ahí hasta la Fase 5.
3. Suscripciones de datos de mercado: ninguna por ahora (el sistema usa sus propias fuentes).
4. Sin ingresar dinero real todavía. Si se ingresa, transferencia SEPA desde una cuenta a tu nombre.
5. Avisar a Claude para el hito 2.5: acceso por API a la cuenta paper y consultas Flex (actividad
   diaria y posiciones). El token lo pondrás tú en `.env`, nunca en el chat.
