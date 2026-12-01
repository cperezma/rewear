"""Capa que mantiene Redis, MongoDB y Neo4j coherentes con la base SQL (fuente de verdad).

Ningún fallo de un servicio auxiliar debe romper la operación principal: se registra
en el log y el sistema sigue funcionando (el grafo se puede reconstruir después).
"""
import logging

from .models import Look, Prenda
from .services import mongo_service, neo4j_service, redis_service

logger = logging.getLogger("armario")


def _seguro(descripcion, funcion, *args, **kwargs):
    try:
        return funcion(*args, **kwargs)
    except Exception as exc:  # noqa: BLE001 - frontera con servicios externos
        logger.warning("Sincronización fallida (%s): %s", descripcion, exc)
        return None


def datos_prenda(prenda):
    return {
        "id": prenda.id, "nombre": prenda.nombre, "tipo": prenda.tipo, "color": prenda.color,
        "usuario_id": prenda.usuario_id, "username": prenda.usuario.username,
    }


def datos_look(look):
    return {
        "id": look.id, "nombre": look.nombre, "usuario_id": look.usuario_id,
        "username": look.usuario.username, "prendas_ids": list(look.prendas.values_list("id", flat=True)),
    }


def prenda_guardada(prenda_id, creada):
    prenda = Prenda.objects.select_related("usuario").filter(pk=prenda_id).first()
    if prenda is None:
        return
    _seguro("neo4j prenda", neo4j_service.sync_prenda, datos_prenda(prenda))
    if not creada:
        _seguro("mongo renombrar", mongo_service.renombrar_prenda_en_eventos, prenda.id, prenda.nombre, prenda.tipo)
    _seguro("redis invalidar", redis_service.cache_invalidar_usuario, prenda.usuario_id)


def prenda_borrada(prenda_id, usuario_id):
    _seguro("neo4j borrar prenda", neo4j_service.borrar_prenda, prenda_id)
    _seguro("redis invalidar", redis_service.cache_invalidar_usuario, usuario_id)


def look_guardado(look_id):
    look = Look.objects.select_related("usuario").filter(pk=look_id).first()
    if look is None:
        return
    _seguro("neo4j look", neo4j_service.sync_look, datos_look(look))
    _seguro("redis invalidar", redis_service.cache_invalidar_usuario, look.usuario_id)


def look_borrado(look_id, usuario_id):
    _seguro("neo4j borrar look", neo4j_service.borrar_look, look_id)
    _seguro("redis invalidar", redis_service.cache_invalidar_usuario, usuario_id)


def reconstruir_grafo():
    """Recrea todo el grafo desde SQL. Devuelve el resumen de nodos y relaciones."""
    from django.contrib.auth.models import User

    usuarios = [{"id": u.id, "username": u.username} for u in User.objects.all()]
    prendas = [
        {"id": p.id, "nombre": p.nombre, "tipo": p.tipo, "color": p.color, "usuario_id": p.usuario_id}
        for p in Prenda.objects.all()
    ]
    looks = [
        {"id": l.id, "nombre": l.nombre, "usuario_id": l.usuario_id,
         "prendas_ids": list(l.prendas.values_list("id", flat=True))}
        for l in Look.objects.prefetch_related("prendas")
    ]
    neo4j_service.reconstruir(usuarios, prendas, looks)
    redis_service.cache_vaciar()
    return neo4j_service.contar()
