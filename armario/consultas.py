"""Consultas costosas con caché en Redis (TTL + invalidación al modificar datos)."""
import time

from django.conf import settings

from .constantes import ETIQUETAS_EVENTO
from .services import mongo_service, neo4j_service, redis_service


def construir_dashboard(usuario):
    """Calcula las métricas del usuario a partir de MongoDB (agregaciones) y SQL."""
    usos = mongo_service.usos_por_prenda(usuario.id)
    prendas = [
        {"id": p.id, "nombre": p.nombre, "tipo": p.get_tipo_display(), "usos": usos.get(p.id, 0)}
        for p in usuario.prendas.all()
    ]
    mas = sorted((p for p in prendas if p["usos"] > 0), key=lambda p: -p["usos"])[:5]
    menos = sorted(prendas, key=lambda p: (p["usos"], p["nombre"]))[:5]
    por_tipo = [
        {"tipo": t["tipo"], "etiqueta": ETIQUETAS_EVENTO.get(t["tipo"], t["tipo"]), "total": t["total"]}
        for t in mongo_service.eventos_por_tipo(usuario.id)
    ]
    return {
        "prendas_mas_usadas": mas,
        "prendas_menos_usadas": menos,
        "looks_mas_usados": mongo_service.looks_mas_usados(usuario.id),
        "actividad_por_dia": mongo_service.actividad_por_dia(usuario.id),
        "eventos_por_tipo": por_tipo,
        "total_prendas": len(prendas),
        "total_looks": usuario.looks.count(),
        "total_eventos": sum(t["total"] for t in por_tipo),
    }


def obtener_dashboard(usuario, usar_cache=True):
    """Devuelve (datos, origen, milisegundos). origen: 'redis' o 'mongodb'."""
    inicio = time.perf_counter()
    clave = redis_service.clave_dashboard(usuario.id)
    if usar_cache:
        datos = redis_service.cache_get(clave)
        if datos is not None:
            return datos, "redis", (time.perf_counter() - inicio) * 1000
    datos = construir_dashboard(usuario)
    if usar_cache:
        redis_service.cache_set(clave, datos, settings.CACHE_CONSULTAS_TTL)
    return datos, "mongodb", (time.perf_counter() - inicio) * 1000


def obtener_recomendaciones(usuario, prenda, usar_cache=True):
    """Devuelve (resultado, origen, milisegundos). origen: 'redis' o 'neo4j'."""
    inicio = time.perf_counter()
    clave = redis_service.clave_recomendacion(usuario.id, prenda.id)
    if usar_cache:
        datos = redis_service.cache_get(clave)
        if datos is not None:
            return datos, "redis", (time.perf_counter() - inicio) * 1000
    datos = neo4j_service.recomendar(usuario.id, prenda.id)
    if usar_cache:
        redis_service.cache_set(clave, datos, settings.CACHE_RECOMENDACIONES_TTL)
    return datos, "neo4j", (time.perf_counter() - inicio) * 1000
