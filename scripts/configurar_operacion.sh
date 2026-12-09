#!/bin/bash
# Configura en .env lo que necesita la operación diaria (hito 2.6): correo de avisos, señal de vida
# externa y disco de copias. Lo ejecuta el titular en su Terminal: pide cada dato, no muestra la
# contraseña ni la escribe en ningún otro sitio, y deja .env con permisos 600. Un dato vacío deja
# el valor que hubiera. Después, Claude reinicia Dagster y prueba cada pieza.
#
# Uso:  bash ~/Inversion/scripts/configurar_operacion.sh
set -eu
ENV_FILE="$(cd "$(dirname "$0")/.." && pwd)/.env"
[ -f "$ENV_FILE" ] || { echo "No encuentro $ENV_FILE"; exit 1; }

put() {  # put CLAVE VALOR: sustituye o añade la línea, sin mostrar el valor
    local key="$1" value="$2" tmp
    [ -n "$value" ] || return 0
    tmp="$(mktemp "${ENV_FILE}.XXXXXX")"
    chmod 600 "$tmp"
    grep -v "^${key}=" "$ENV_FILE" > "$tmp" || true
    printf '%s=%s\n' "$key" "$value" >> "$tmp"
    mv "$tmp" "$ENV_FILE"
    echo "  ✔ $key guardada"
}

echo "1) Correo de avisos (Gmail con contraseña de aplicación; Intro para saltar)"
read -r -p "   Cuenta de Gmail que envía: " smtp_user
read -r -s -p "   Contraseña de aplicación (16 letras; no se ve al escribir): " smtp_pass; echo
read -r -p "   Correo donde recibir los avisos: " alert_to
if [ -n "$smtp_user" ] && [ -n "$smtp_pass" ]; then
    put SMTP_HOST smtp.gmail.com
    put SMTP_PORT 587
    put SMTP_USER "$smtp_user"
    put SMTP_PASSWORD "$(printf '%s' "$smtp_pass" | tr -d ' ')"
    put ALERT_TO "${alert_to:-$smtp_user}"
fi
unset smtp_pass

echo "2) Señal de vida (URL de ping de healthchecks.io; Intro para saltar)"
read -r -p "   URL (https://hc-ping.com/...): " hc
case "$hc" in
    ""|https://hc-ping.com/*) put HEALTHCHECK_URL "$hc" ;;
    *) echo "  ✘ no empieza por https://hc-ping.com/: no se guarda" ;;
esac

echo "3) Disco de copias (Intro para saltar)"
ls /Volumes
read -r -p "   Nombre del disco externo tal como aparece arriba: " disk
if [ -n "$disk" ]; then
    if [ -d "/Volumes/$disk" ] && [ "$disk" != "Macintosh HD" ]; then
        mkdir -p "/Volumes/$disk/inversion-copias"
        touch "/Volumes/$disk/inversion-copias/.inversion-backup"
        put INVERSION_BACKUP_DIR "/Volumes/$disk/inversion-copias"
    else
        echo "  ✘ /Volumes/$disk no es un disco externo conectado: no se guarda"
    fi
fi

chmod 600 "$ENV_FILE"
echo "Hecho. Dile a Claude «listo»."
