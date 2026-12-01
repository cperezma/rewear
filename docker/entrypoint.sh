#!/bin/sh
set -e

mkdir -p /app/data
python manage.py migrate --noinput
python manage.py collectstatic --noinput

if [ "$CARGAR_DATOS_EJEMPLO" = "1" ]; then
    python manage.py cargar_datos
fi

exec "$@"
