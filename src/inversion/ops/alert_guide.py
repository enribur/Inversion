"""Qué significa cada tipo de alerta y qué hacer (petición del titular, 2026-12-15/16).

Cada alerta llega con un texto técnico (el motivo); esto añade, por tipo, una frase de lo que ha
pasado y los pasos para el titular, pensados para leerlos en el móvil: lo que puede hacer él (IB
Gateway en el Mac, la app de IBKR) y cuándo basta con avisar. El panel de Dagster solo se abre
desde el propio Mac (localhost), así que no es el primer paso. Un test exige una entrada para cada
tipo de alerta que el código puede dar.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Guide:
    what: str  # qué ha pasado, en una frase
    todo: str  # qué hacer


AVISAME = "Si no está claro o se repite, avísame con el texto de la alerta."

GUIDES: dict[str, Guide] = {
    "api_solo_lectura": Guide(
        "IB Gateway tiene la API en modo «solo lectura»: IBKR rechazará las órdenes.",
        "En IB Gateway (en el Mac o desde el iPad con Screens): Configure → Settings → API → "
        "Settings, desmarca «Read-Only API» y pulsa Aplicar. Si es antes de las 11:00, el envío "
        "de hoy saldrá a su hora.",
    ),
    "broker_caido": Guide(
        "IB Gateway no responde o no tiene la sesión iniciada.",
        "Abre IB Gateway en el Mac e inicia sesión (usuario, contraseña y la confirmación en "
        "IBKR Mobile). Si el aviso es de las 10:05, hazlo antes de las 11:00 y el envío saldrá a "
        "su hora; si ya pasaron las 11:00, las órdenes se reintentan solas en la siguiente "
        "sesión. IBKR pide volver a iniciar sesión una vez por semana.",
    ),
    "congelado": Guide(
        "El sistema ha congelado la cuenta: no enviará ninguna orden hasta que se revise.",
        "Lee el motivo. Si dice «reconciliación fallida», compara en la app de IBKR (Cartera y "
        "Efectivo) las posiciones y la caja con las que indica. No operes a mano en IBKR. Cuando "
        "se sepa la causa, pídeme descongelar con el motivo: queda registrado a tu nombre. "
        "Mientras tanto el sistema sigue decidiendo, pero no opera.",
    ),
    "congelado_riesgo": Guide(
        "Congelación de riesgo: solo se permiten ventas y compras de liquidez.",
        "Salta por una pérdida diaria anómala. Hoy no hace falta hacer nada: el sistema solo "
        "reduce riesgo. Si la pérdida fue por un dato erróneo, pídeme descongelar con el motivo.",
    ),
    "dagster": Guide(
        "Ha fallado un trabajo programado.",
        "Si es de las copias (copia_seguridad o prueba_restauracion), comprueba que el disco "
        "«Inversion» está conectado y desbloqueado. Si es de IBKR o de datos, se reintenta en su "
        "próximo horario. " + AVISAME,
    ),
    "datos_corruptos": Guide(
        "Un precio de hoy es absurdo frente a los días anteriores.",
        "La clase afectada queda sin decisión hoy (el sistema se abstiene en vez de usarlo). Un "
        "día suelto no necesita nada; si se repite al día siguiente, avísame: puede ser un split "
        "o un cambio del proveedor de datos.",
    ),
    "descongelado": Guide(
        "La cuenta se ha descongelado.",
        "Informativo: comprueba que lo pediste tú. Si no, avísame de inmediato.",
    ),
    "envio_bloqueado": Guide(
        "El envío de las 11:00 no ha salido porque no se puede conciliar la cuenta.",
        "Falta un extracto de IBKR que el sistema necesita para cuadrar la caja. No envíes "
        "órdenes a mano; avísame para recuperarlo del archivo o de las copias.",
    ),
    "envio_simultaneo": Guide(
        "El envío coincidió con otro proceso de la misma cuenta y no ha salido.",
        "Las órdenes se reintentan solas en la siguiente sesión. " + AVISAME,
    ),
    "flex": Guide(
        "Algo con el extracto diario de IBKR (Flex).",
        "Según el motivo: «disponible es del…» o sin respuesta → IBKR aún no lo ha generado; si "
        "sigue a las 10:30 no hay decisión hoy y el día se recupera solo mañana. «apartado sin "
        "apuntar» → un movimiento de caja que el sistema no sabe apuntar (intereses, una "
        "retirada…): no toques nada y avísame; si descuadra la caja, la cuenta se congelará a "
        "las 11:00 hasta revisarlo. «sin apuntar» → una ejecución no cuadra con IBKR: avísame.",
    ),
    "hombre_muerto": Guide(
        "El proceso diario no ha corrido: por seguridad, hoy no se opera.",
        "Suele ser que el Mac estuvo apagado o Docker parado. Comprueba que el Mac está encendido "
        "y Docker abierto; el sistema se recupera solo en la siguiente mañana. " + AVISAME,
    ),
    "orden_viva": Guide(
        "IBKR mantiene abierta una orden de un día anterior.",
        "Suele pasar tras un día con la bolsa cerrada. El sistema no la reenvía para no "
        "duplicarla. Mira en la app de IBKR (Órdenes) si sigue abierta; no la canceles sin "
        "decírmelo.",
    ),
    "simulacro": Guide(
        "Aviso del simulacro de órdenes en la cuenta paper.",
        "Solo afecta al simulacro, no a la cartera. Avísame con el texto de la alerta.",
    ),
    "simulacro_fin": Guide(
        "El simulacro de órdenes ha terminado.",
        "No hace falta nada. Deja «API solo lectura» DESMARCADA en IB Gateway: la subcuenta "
        "envía sus órdenes por la API y con la casilla marcada IBKR las rechaza.",
    ),
    "verificador": Guide(
        "El verificador independiente ha rechazado el lote de órdenes.",
        "Una segunda comprobación, separada del motor, vio algo incoherente (precio fuera de "
        "rango, tamaño o caja). Hoy no sale nada y el lote queda vetado. No envíes órdenes a "
        "mano; avísame para revisarlo.",
    ),
    "abstencion": Guide(
        "El Risk Engine no decide hoy.",
        "Falta un dato fiable (un precio antiguo o erróneo) o la configuración necesita tu "
        "revisión. No se crean órdenes nuevas. Si se repite más de dos sesiones, avísame.",
    ),
    "caida_fuerte": Guide(
        "La renta variable ha caído un 5 % o más en una sola sesión.",
        "No hay que hacer nada y es mejor no reaccionar en caliente. La renta variable es "
        "≈ 30 % de la cartera; si la caída acumulada se acerca a tu límite, el sistema baja "
        "escalones por sí solo. Vender tras estas caídas no mejoró a mantener en la prueba del "
        "preregistro 4.9.",
    ),
    "fuera_de_banda": Guide(
        "El peso real de alguna clase ha salido de su banda entre dos revisiones mensuales.",
        "No hay que hacer nada: es un aviso para medir cuántas veces pasa (Fase 4). La próxima "
        "revisión mensual lo corrige; si se repite mucho, se estudiará con un preregistro.",
    ),
    "diario_sin_foto": Guide(
        "La decisión de hoy se ha tomado, pero no se ha guardado su foto en el diario.",
        "La operación sigue normal: solo falta el registro de las entradas de esa decisión. "
        "Avísame para corregirlo antes de la próxima mañana.",
    ),
    "veto": Guide(
        "El Risk Engine ha vetado un cambio y mantiene los objetivos anteriores.",
        "Es el sistema protegiéndose con sus límites. Si se repite varios días, avísame.",
    ),
    "calidad_bloqueo": Guide(
        "Los controles de calidad han bloqueado un dato de una de las ETFs del sistema.",
        "No hay que hacer nada hoy: el sistema ya no usa ese precio o ese evento. Si el bloqueo "
        "cae en la última sesión, la mañana se abstendrá por precio atrasado hasta que llegue uno "
        "bueno. Si el aviso se repite varios días con la misma ETF, avísame: puede ser un error "
        "del proveedor que haya que comunicar.",
    ),
    "disco": Guide(
        "Queda poco espacio en un disco que usa el sistema (base de datos o disco de copias).",
        "Si es el disco de copias, conecta el disco externo o libera espacio en él (las copias "
        "antiguas se podan solas). Si es el del Mac, libera espacio (Docker puede crecer). Con el "
        "disco lleno, la base de datos se detiene y las copias fallan.",
    ),
    "servicio_caido": Guide(
        "Un servicio auxiliar del sistema no responde.",
        "Abre Docker Desktop en el Mac y comprueba que los contenedores de «inversion» están en "
        "marcha (Start si alguno está parado). La operación diaria sigue si el que falta es "
        "MLflow; si es la base de datos, no.",
    ),
    "flex_token": Guide(
        "El token del extracto diario de IBKR (Flex) caduca pronto, o falta su fecha.",
        "Renuévalo en el Portal de IBKR (Informes → Configuración → Flex Web Service), cambia "
        "IBKR_FLEX_TOKEN en .env y pon la nueva fecha en IBKR_FLEX_TOKEN_CADUCA (aaaa-mm-dd). "
        "No me pegues el token: escríbelo tú en .env.",
    ),
    "sin_envio": Guide(
        "El envío de hoy no ha salido.",
        "Las órdenes se reintentan en la siguiente sesión de su ventana. " + AVISAME,
    ),
}

DEFAULT = Guide("Alerta del sistema.", "Lee el motivo. " + AVISAME)


def guide(kind: str) -> Guide:
    return GUIDES.get(kind, DEFAULT)
