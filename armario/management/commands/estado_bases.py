"""Muestra qué hay en cada base de datos. Útil como evidencia y durante la demostración."""
from django.contrib.auth.models import User
from django.core.management.base import BaseCommand

from armario.models import Look, Prenda
from armario.services import mongo_service, neo4j_service, redis_service


class Command(BaseCommand):
    help = "Resume el contenido de SQL, Redis, MongoDB y Neo4j."

    def handle(self, *args, **opciones):
        w = self.stdout.write
        w("== SQL (SQLite) ==")
        w(f"usuarios={User.objects.count()} prendas={Prenda.objects.count()} looks={Look.objects.count()}")

        w("\n== Redis ==")
        try:
            r = redis_service.get_redis()
            for patron in ("otp:*", "cache:*", "metricas:*"):
                for clave in sorted(r.scan_iter(match=patron)):
                    w(f"{clave:40s} ttl={r.ttl(clave)}")
            w(str(redis_service.metricas()))
        except Exception as exc:  # noqa: BLE001
            w(f"Redis no disponible: {exc}")

        w("\n== MongoDB (colección actividad) ==")
        try:
            w(f"documentos={mongo_service.total_eventos()}  por tipo={mongo_service.eventos_por_tipo()}")
            for doc in mongo_service.actividad().find().sort("fecha", -1).limit(3):
                w(str(doc))
        except Exception as exc:  # noqa: BLE001
            w(f"MongoDB no disponible: {exc}")

        w("\n== Neo4j ==")
        try:
            w(str(neo4j_service.contar()))
        except Exception as exc:  # noqa: BLE001
            w(f"Neo4j no disponible: {exc}")
