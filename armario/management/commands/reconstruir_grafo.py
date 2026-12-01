from django.core.management.base import BaseCommand

from armario import sincronizacion


class Command(BaseCommand):
    help = "Reconstruye el grafo de Neo4j a partir de los datos de la base SQL (fuente de verdad)."

    def handle(self, *args, **opciones):
        resumen = sincronizacion.reconstruir_grafo()
        self.stdout.write(self.style.SUCCESS(f"Grafo reconstruido: {resumen}"))
