#!/bin/sh
# Comprueba que todos los servicios están activos. Úsalo tras `docker compose up --build -d`.
set -e
echo "== docker compose ps =="
docker compose ps
echo
echo "== Salud de la aplicación (SQL, Redis, MongoDB, Neo4j) =="
curl -s http://localhost:8000/salud/ || echo "La aplicación aún no responde"
echo
