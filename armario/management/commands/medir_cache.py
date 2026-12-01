"""Mide el tiempo de respuesta con y sin caché Redis (evidencia para la memoria)."""
import statistics

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError

from armario import consultas
from armario.services import redis_service


class Command(BaseCommand):
    help = "Compara el tiempo de dashboard y recomendaciones con y sin caché de Redis."

    def add_arguments(self, parser):
        parser.add_argument("--usuario", default="ana")
        parser.add_argument("--repeticiones", type=int, default=30)

    def handle(self, *args, **opciones):
        usuario = User.objects.filter(username=opciones["usuario"]).first()
        if usuario is None:
            raise CommandError("El usuario no existe. Ejecuta antes `manage.py cargar_datos`.")
        n = opciones["repeticiones"]
        prenda = usuario.prendas.filter(looks__isnull=False).distinct().first() or usuario.prendas.first()
        if prenda is None:
            raise CommandError("El usuario no tiene prendas.")

        mediciones = {
            "Dashboard (agregaciones MongoDB)": lambda c: consultas.obtener_dashboard(usuario, usar_cache=c),
            f"Recomendaciones Neo4j ({prenda.nombre})": lambda c: consultas.obtener_recomendaciones(usuario, prenda, usar_cache=c),
        }
        self.stdout.write(f"{n} repeticiones por caso, usuario «{usuario.username}»\n")
        self.stdout.write(f"{'Consulta':48s} {'Sin caché (ms)':>15s} {'Con caché (ms)':>15s} {'Mejora':>8s}")
        for nombre, ejecutar in mediciones.items():
            ejecutar(False)  # calentamiento de conexiones
            sin = [ejecutar(False)[2] for _ in range(n)]
            redis_service.cache_invalidar_usuario(usuario.id)
            ejecutar(True)  # primera llamada: fallo de caché, calcula y guarda en Redis
            con = [ejecutar(True)[2] for _ in range(n)]
            media_sin, media_con = statistics.mean(sin), statistics.mean(con)
            self.stdout.write(f"{nombre:48s} {media_sin:15.2f} {media_con:15.2f} {media_sin / media_con:7.1f}x")
        self.stdout.write("\nMétricas de Redis: " + str(redis_service.metricas()))
