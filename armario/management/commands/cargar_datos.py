"""Carga datos de ejemplo reproducibles: usuarios, prendas, looks y actividad.

Es idempotente: se puede ejecutar varias veces sin duplicar datos.
Usuarios de prueba: ana, luis, marta (y el administrador «admin»), todos con DEMO_PASSWORD.
"""
import random
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.models import User
from django.core.management.base import BaseCommand
from django.utils import timezone

from armario import sincronizacion
from armario.models import Look, Prenda
from armario.services import mongo_service

DATOS = {
    "ana": {
        "prendas": [
            ("Camiseta blanca", "camiseta", "blanco", "todo"), ("Camisa vaquera", "camisa", "azul", "entretiempo"),
            ("Jersey de punto", "jersey", "beige", "invierno"), ("Vaquero azul", "pantalon", "azul", "todo"),
            ("Falda plisada", "falda", "negro", "todo"), ("Zapatillas blancas", "calzado", "blanco", "todo"),
            ("Botines negros", "calzado", "negro", "invierno"), ("Abrigo camel", "abrigo", "camel", "invierno"),
            ("Bolso marrón", "accesorio", "marrón", "todo"),
        ],
        "looks": {
            "Casual de diario": ["Camiseta blanca", "Vaquero azul", "Zapatillas blancas"],
            "Oficina": ["Camisa vaquera", "Falda plisada", "Botines negros"],
            "Frío urbano": ["Jersey de punto", "Vaquero azul", "Botines negros", "Abrigo camel"],
            "Fin de semana": ["Camiseta blanca", "Falda plisada", "Zapatillas blancas", "Bolso marrón"],
        },
    },
    "luis": {
        "prendas": [
            ("Camiseta negra", "camiseta", "negro", "todo"), ("Camisa blanca", "camisa", "blanco", "todo"),
            ("Sudadera gris", "jersey", "gris", "invierno"), ("Vaquero negro", "pantalon", "negro", "todo"),
            ("Chino beige", "pantalon", "beige", "verano"), ("Zapatillas negras", "calzado", "negro", "todo"),
            ("Botas marrones", "calzado", "marrón", "invierno"), ("Chaqueta tejana", "abrigo", "azul", "entretiempo"),
            ("Gorra negra", "accesorio", "negro", "verano"),
        ],
        "looks": {
            "Diario": ["Camiseta negra", "Vaquero negro", "Zapatillas negras"],
            "Elegante": ["Camisa blanca", "Chino beige", "Botas marrones"],
            "Invierno": ["Sudadera gris", "Vaquero negro", "Chaqueta tejana", "Zapatillas negras"],
            "Verano": ["Camiseta negra", "Chino beige", "Gorra negra"],
        },
    },
    "marta": {
        "prendas": [
            ("Camiseta de rayas", "camiseta", "azul", "todo"), ("Blusa blanca", "camisa", "blanco", "todo"),
            ("Jersey rojo", "jersey", "rojo", "invierno"), ("Pantalón negro", "pantalon", "negro", "todo"),
            ("Falda vaquera", "falda", "azul", "verano"), ("Vestido floral", "vestido", "multicolor", "verano"),
            ("Sandalias", "calzado", "marrón", "verano"), ("Zapatillas blancas", "calzado", "blanco", "todo"),
            ("Abrigo gris", "abrigo", "gris", "invierno"),
        ],
        "looks": {
            "Verano": ["Vestido floral", "Sandalias"],
            "Casual": ["Camiseta de rayas", "Falda vaquera", "Zapatillas blancas"],
            "Trabajo": ["Blusa blanca", "Pantalón negro", "Zapatillas blancas"],
            "Invierno": ["Jersey rojo", "Pantalón negro", "Abrigo gris", "Zapatillas blancas"],
        },
    },
}


class Command(BaseCommand):
    help = "Carga usuarios, prendas, looks y actividad de ejemplo (idempotente)."

    def handle(self, *args, **opciones):
        aleatorio = random.Random(42)
        activa_antes = settings.SINCRONIZACION_ACTIVA
        settings.SINCRONIZACION_ACTIVA = False  # el grafo se reconstruye una sola vez al final
        try:
            admin, creado = User.objects.get_or_create(
                username="admin", defaults={"email": "admin@rewear.local", "is_staff": True, "is_superuser": True})
            if creado:
                admin.set_password(settings.DEMO_PASSWORD)
                admin.save()
            for nombre, datos in DATOS.items():
                self._cargar_usuario(nombre, datos, aleatorio)
        finally:
            settings.SINCRONIZACION_ACTIVA = activa_antes

        try:
            resumen = sincronizacion.reconstruir_grafo()
            self.stdout.write(f"Grafo de Neo4j reconstruido: {resumen}")
        except Exception as exc:  # noqa: BLE001
            self.stderr.write(f"Aviso: no se pudo sincronizar Neo4j ({exc}). Usa `manage.py reconstruir_grafo`.")
        self.stdout.write(self.style.SUCCESS("Datos de ejemplo listos. Usuarios: ana, luis, marta, admin."))

    def _cargar_usuario(self, nombre, datos, aleatorio):
        usuario, creado = User.objects.get_or_create(username=nombre, defaults={"email": f"{nombre}@rewear.local"})
        if creado:
            usuario.set_password(settings.DEMO_PASSWORD)
            usuario.save()
        if usuario.prendas.exists():
            return
        prendas = {}
        for n, tipo, color, temporada in datos["prendas"]:
            prendas[n] = Prenda.objects.create(usuario=usuario, nombre=n, tipo=tipo, color=color, temporada=temporada)
        looks = {}
        for n, miembros in datos["looks"].items():
            look = Look.objects.create(usuario=usuario, nombre=n, favorito=(n == list(datos["looks"])[0]))
            look.prendas.set([prendas[m] for m in miembros])
            looks[n] = look
        self._cargar_actividad(usuario, looks, prendas, aleatorio)

    def _cargar_actividad(self, usuario, looks, prendas, aleatorio):
        try:
            if mongo_service.actividad().count_documents({"usuario_id": usuario.id}):
                return
            ahora = timezone.now()
            docs = []
            lista_looks = list(looks.values())
            pesos = [5, 3, 2, 1][: len(lista_looks)]
            for _ in range(24):
                look = aleatorio.choices(lista_looks, weights=pesos)[0]
                docs.append({
                    "usuario_id": usuario.id, "tipo": "uso_look", "nota": "",
                    "fecha": ahora - timedelta(days=aleatorio.randint(0, 29), hours=aleatorio.randint(0, 12)),
                    "look": {"id": look.id, "nombre": look.nombre},
                    "prendas": [{"id": p.id, "nombre": p.nombre, "tipo": p.tipo} for p in look.prendas.all()],
                })
            for _ in range(6):
                p = aleatorio.choice(list(prendas.values()))
                docs.append({
                    "usuario_id": usuario.id, "tipo": "uso_prenda", "nota": "",
                    "fecha": ahora - timedelta(days=aleatorio.randint(0, 29), hours=aleatorio.randint(0, 12)),
                    "prendas": [{"id": p.id, "nombre": p.nombre, "tipo": p.tipo}],
                })
            mongo_service.registrar_eventos_masivo(docs)
        except Exception as exc:  # noqa: BLE001
            self.stderr.write(f"Aviso: no se pudo cargar actividad en MongoDB para {usuario.username}: {exc}")
