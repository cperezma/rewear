"""MongoDB (PyMongo): historial y actividad del usuario + agregaciones del dashboard.

Colección `actividad` (documento representativo):
    {
      "usuario_id": 7, "tipo": "uso_look", "fecha": ISODate(...),
      "look": {"id": 3, "nombre": "Casual de domingo"},
      "prendas": [{"id": 12, "nombre": "Camiseta blanca", "tipo": "camiseta"}, ...],
      "nota": "Con lluvia"
    }
La estructura es flexible (según el tipo de evento hay `look`, `prendas` o ambos),
pero un validador $jsonSchema garantiza los campos mínimos.
"""
import logging
from datetime import timedelta

from bson import ObjectId
from bson.errors import InvalidId
from django.conf import settings
from django.utils import timezone
from pymongo import DESCENDING, MongoClient
from pymongo.errors import CollectionInvalid

from ..constantes import TIPOS_EVENTO

logger = logging.getLogger("armario")

_cliente = None
_preparada = False

VALIDADOR = {
    "$jsonSchema": {
        "bsonType": "object",
        "required": ["usuario_id", "tipo", "fecha"],
        "properties": {
            "usuario_id": {"bsonType": ["int", "long"]},
            "tipo": {"enum": TIPOS_EVENTO},
            "fecha": {"bsonType": "date"},
            "nota": {"bsonType": "string"},
            "prendas": {"bsonType": "array", "items": {"bsonType": "object", "required": ["id", "nombre"]}},
        },
    }
}


def get_db():
    global _cliente
    if _cliente is None:
        _cliente = MongoClient(
            host=settings.MONGO_HOST,
            port=settings.MONGO_PORT,
            username=settings.MONGO_USER or None,
            password=settings.MONGO_PASSWORD or None,
            authSource="admin",
            serverSelectionTimeoutMS=3000,
            tz_aware=True,
        )
    return _cliente[settings.MONGO_DB]


def ping():
    get_db().command("ping")
    return True


def actividad():
    """Devuelve la colección, creándola con validador e índices la primera vez."""
    global _preparada
    db = get_db()
    if not _preparada:
        try:
            if "actividad" not in db.list_collection_names():
                db.create_collection("actividad", validator=VALIDADOR)
        except CollectionInvalid:
            pass  # otro proceso la creó a la vez
        db["actividad"].create_index([("usuario_id", 1), ("fecha", -1)])
        db["actividad"].create_index([("tipo", 1)])
        _preparada = True
    return db["actividad"]


def _oid(valor):
    try:
        return ObjectId(valor)
    except (InvalidId, TypeError):
        return None


def _snapshot_prendas(prendas):
    return [{"id": p["id"], "nombre": p["nombre"], "tipo": p.get("tipo", "")} for p in prendas]


# ------------------------------------------------------------------- CREATE
def registrar_evento(usuario_id, tipo, prendas=None, look=None, nota=""):
    """insert_one: registra un evento de actividad."""
    doc = {"usuario_id": usuario_id, "tipo": tipo, "fecha": timezone.now(), "nota": nota or ""}
    if prendas:
        doc["prendas"] = _snapshot_prendas(prendas)
    if look:
        doc["look"] = {"id": look["id"], "nombre": look["nombre"]}
    return str(actividad().insert_one(doc).inserted_id)


def registrar_eventos_masivo(documentos):
    """insert_many: carga de varios eventos (datos de ejemplo)."""
    if not documentos:
        return 0
    return len(actividad().insert_many(documentos).inserted_ids)


# --------------------------------------------------------------------- READ
def listar_eventos(usuario_id, tipo=None, limite=50):
    """find con filtros, orden y límite."""
    filtro = {"usuario_id": usuario_id}
    if tipo:
        filtro["tipo"] = tipo
    eventos = []
    for doc in actividad().find(filtro).sort("fecha", DESCENDING).limit(limite):
        doc["id"] = str(doc.pop("_id"))
        eventos.append(doc)
    return eventos


def obtener_evento(usuario_id, evento_id):
    oid = _oid(evento_id)
    if oid is None:
        return None
    return actividad().find_one({"_id": oid, "usuario_id": usuario_id})


# ------------------------------------------------------------------- UPDATE
def actualizar_nota(usuario_id, evento_id, nota):
    """update_one: edita la nota de un evento (solo si es del usuario)."""
    oid = _oid(evento_id)
    if oid is None:
        return False
    res = actividad().update_one({"_id": oid, "usuario_id": usuario_id}, {"$set": {"nota": nota}})
    return res.matched_count == 1


def renombrar_prenda_en_eventos(prenda_id, nombre, tipo):
    """update_many: mantiene coherentes las copias del nombre de una prenda."""
    res = actividad().update_many(
        {"prendas.id": prenda_id},
        {"$set": {"prendas.$[p].nombre": nombre, "prendas.$[p].tipo": tipo}},
        array_filters=[{"p.id": prenda_id}],
    )
    return res.modified_count


# ------------------------------------------------------------------- DELETE
def eliminar_evento(usuario_id, evento_id):
    """delete_one."""
    oid = _oid(evento_id)
    if oid is None:
        return False
    return actividad().delete_one({"_id": oid, "usuario_id": usuario_id}).deleted_count == 1


def eliminar_eventos_usuario(usuario_id):
    """delete_many: vacía el historial de un usuario."""
    return actividad().delete_many({"usuario_id": usuario_id}).deleted_count


# ------------------------------------------------------------ AGREGACIONES
_USOS = {"$in": ["uso_look", "uso_prenda"]}


def usos_por_prenda(usuario_id):
    """Devuelve {prenda_id: usos} usando $unwind + $group."""
    pipeline = [
        {"$match": {"usuario_id": usuario_id, "tipo": _USOS}},
        {"$unwind": "$prendas"},
        {"$group": {"_id": "$prendas.id", "usos": {"$sum": 1}}},
    ]
    return {fila["_id"]: fila["usos"] for fila in actividad().aggregate(pipeline)}


def looks_mas_usados(usuario_id, limite=5):
    pipeline = [
        {"$match": {"usuario_id": usuario_id, "tipo": "uso_look"}},
        {"$group": {"_id": "$look.id", "nombre": {"$last": "$look.nombre"}, "usos": {"$sum": 1}}},
        {"$sort": {"usos": -1}},
        {"$limit": limite},
    ]
    return [{"id": f["_id"], "nombre": f["nombre"], "usos": f["usos"]} for f in actividad().aggregate(pipeline)]


def actividad_por_dia(usuario_id, dias=30):
    desde = timezone.now() - timedelta(days=dias)
    pipeline = [
        {"$match": {"usuario_id": usuario_id, "tipo": _USOS, "fecha": {"$gte": desde}}},
        {"$group": {"_id": {"$dateToString": {"format": "%Y-%m-%d", "date": "$fecha", "timezone": "Europe/Madrid"}},
                    "eventos": {"$sum": 1}}},
        {"$sort": {"_id": 1}},
    ]
    return [{"dia": f["_id"], "eventos": f["eventos"]} for f in actividad().aggregate(pipeline)]


def eventos_por_tipo(usuario_id=None):
    """Cuenta eventos por tipo; sin usuario, es el resumen global (panel de administración)."""
    pipeline = []
    if usuario_id is not None:
        pipeline.append({"$match": {"usuario_id": usuario_id}})
    pipeline += [{"$group": {"_id": "$tipo", "total": {"$sum": 1}}}, {"$sort": {"total": -1}}]
    return [{"tipo": f["_id"], "total": f["total"]} for f in actividad().aggregate(pipeline)]


def usuarios_mas_activos(limite=5):
    pipeline = [
        {"$group": {"_id": "$usuario_id", "eventos": {"$sum": 1}}},
        {"$sort": {"eventos": -1}},
        {"$limit": limite},
    ]
    return [{"usuario_id": f["_id"], "eventos": f["eventos"]} for f in actividad().aggregate(pipeline)]


def total_eventos():
    return actividad().count_documents({})
