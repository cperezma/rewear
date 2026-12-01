"""Neo4j: grafo de prendas y looks para generar recomendaciones con Cypher.

Modelo de grafo:
    (:Usuario {id, username}) -[:TIENE]->  (:Prenda {id, nombre, tipo, color, usuario_id})
    (:Usuario)                -[:CREO]->   (:Look   {id, nombre, usuario_id})
    (:Look)                   -[:INCLUYE]-> (:Prenda)

Dos prendas "combinan" cuando aparecen juntas en algún look. SQL es la fuente de
verdad: el grafo se mantiene con señales de Django y se puede reconstruir entero
con `python manage.py reconstruir_grafo`.
"""
import logging

from django.conf import settings
from neo4j import GraphDatabase

from ..constantes import TIPOS

logger = logging.getLogger("armario")

_driver = None
_esquema_listo = False

CONSULTA_PROPIAS = """
MATCH (p:Prenda {id: $pid})<-[:INCLUYE]-(l:Look)-[:INCLUYE]->(o:Prenda)
WHERE o.id <> p.id AND o.usuario_id = $uid AND l.usuario_id = $uid
RETURN o.id AS id, o.nombre AS nombre, o.tipo AS tipo, o.color AS color,
       count(DISTINCT l) AS veces
ORDER BY veces DESC, nombre
LIMIT 5
"""

CONSULTA_COLABORATIVA = """
MATCH (p:Prenda {id: $pid})
MATCH (:Prenda {tipo: p.tipo})<-[:INCLUYE]-(l:Look)-[:INCLUYE]->(otra:Prenda)
WHERE otra.tipo <> p.tipo AND l.usuario_id <> $uid
WITH p, otra.tipo AS tipo_rec, count(DISTINCT l) AS afinidad
MATCH (cand:Prenda {usuario_id: $uid, tipo: tipo_rec})
WHERE cand.id <> p.id
  AND NOT EXISTS { MATCH (cand)<-[:INCLUYE]-(:Look)-[:INCLUYE]->(p) }
RETURN cand.id AS id, cand.nombre AS nombre, cand.tipo AS tipo, cand.color AS color,
       afinidad, p.tipo AS tipo_origen
ORDER BY afinidad DESC, nombre
LIMIT 5
"""


def get_driver():
    global _driver
    if _driver is None:
        _driver = GraphDatabase.driver(
            settings.NEO4J_URI,
            auth=(settings.NEO4J_USER, settings.NEO4J_PASSWORD),
            connection_timeout=5,
        )
    return _driver


def ping():
    get_driver().verify_connectivity()
    return True


def _ejecutar(consultas):
    """Ejecuta varias consultas (texto, parámetros) en una única transacción de escritura."""
    asegurar_esquema()

    def trabajo(tx):
        for texto, params in consultas:
            tx.run(texto, **params).consume()

    with get_driver().session() as sesion:
        sesion.execute_write(trabajo)


def _leer(texto, **params):
    asegurar_esquema()
    with get_driver().session() as sesion:
        return sesion.execute_read(lambda tx: tx.run(texto, **params).data())


def asegurar_esquema():
    """Restricciones de unicidad (idempotente)."""
    global _esquema_listo
    if _esquema_listo:
        return
    with get_driver().session() as sesion:
        for etiqueta in ("Usuario", "Prenda", "Look"):
            sesion.run(
                f"CREATE CONSTRAINT {etiqueta.lower()}_id IF NOT EXISTS "
                f"FOR (n:{etiqueta}) REQUIRE n.id IS UNIQUE"
            ).consume()
    _esquema_listo = True


# ---------------------------------------------------------------- sincronización
def sync_prenda(d):
    _ejecutar([(
        """
        MERGE (u:Usuario {id: $usuario_id}) SET u.username = $username
        MERGE (p:Prenda {id: $id})
          SET p.nombre = $nombre, p.tipo = $tipo, p.color = $color, p.usuario_id = $usuario_id
        MERGE (u)-[:TIENE]->(p)
        """, d)])


def borrar_prenda(prenda_id):
    _ejecutar([("MATCH (p:Prenda {id: $id}) DETACH DELETE p", {"id": prenda_id})])


def sync_look(d):
    """d: id, nombre, usuario_id, username, prendas_ids (lista)."""
    _ejecutar([
        ("""
         MERGE (u:Usuario {id: $usuario_id}) SET u.username = $username
         MERGE (l:Look {id: $id}) SET l.nombre = $nombre, l.usuario_id = $usuario_id
         MERGE (u)-[:CREO]->(l)
         """, d),
        ("MATCH (:Look {id: $id})-[r:INCLUYE]->() DELETE r", {"id": d["id"]}),
        ("""
         MATCH (l:Look {id: $id})
         UNWIND $prendas_ids AS pid
         MATCH (p:Prenda {id: pid})
         MERGE (l)-[:INCLUYE]->(p)
         """, {"id": d["id"], "prendas_ids": d["prendas_ids"]}),
    ])


def borrar_look(look_id):
    _ejecutar([("MATCH (l:Look {id: $id}) DETACH DELETE l", {"id": look_id})])


def reconstruir(usuarios, prendas, looks):
    """Borra el grafo de la aplicación y lo recrea desde los datos de SQL."""
    _ejecutar([
        ("MATCH (n) WHERE n:Usuario OR n:Prenda OR n:Look DETACH DELETE n", {}),
        ("UNWIND $filas AS f MERGE (u:Usuario {id: f.id}) SET u.username = f.username", {"filas": usuarios}),
        ("""
         UNWIND $filas AS f
         MATCH (u:Usuario {id: f.usuario_id})
         MERGE (p:Prenda {id: f.id})
           SET p.nombre = f.nombre, p.tipo = f.tipo, p.color = f.color, p.usuario_id = f.usuario_id
         MERGE (u)-[:TIENE]->(p)
         """, {"filas": prendas}),
        ("""
         UNWIND $filas AS f
         MATCH (u:Usuario {id: f.usuario_id})
         MERGE (l:Look {id: f.id}) SET l.nombre = f.nombre, l.usuario_id = f.usuario_id
         MERGE (u)-[:CREO]->(l)
         WITH l, f
         UNWIND f.prendas_ids AS pid
         MATCH (p:Prenda {id: pid})
         MERGE (l)-[:INCLUYE]->(p)
         """, {"filas": looks}),
    ])


# ---------------------------------------------------------------- recomendaciones
def recomendar(usuario_id, prenda_id):
    """Combina dos estrategias y explica cada resultado.

    - Basada en el historial propio: prendas del usuario que ya aparecen en looks con la prenda.
    - Colaborativa: prendas del usuario cuyo tipo suelen combinar otros usuarios con el tipo de la prenda.
    """
    tipos = dict(TIPOS)
    propias = _leer(CONSULTA_PROPIAS, pid=prenda_id, uid=usuario_id)
    for fila in propias:
        fila["por_que"] = f"Ya la has combinado en {fila['veces']} look(s) con esta prenda."
    colaborativas = _leer(CONSULTA_COLABORATIVA, pid=prenda_id, uid=usuario_id)
    for fila in colaborativas:
        fila["por_que"] = (
            f"Otros usuarios combinan «{tipos.get(fila['tipo_origen'], fila['tipo_origen'])}» con "
            f"«{tipos.get(fila['tipo'], fila['tipo'])}» en {fila['afinidad']} look(s)."
        )
    return {"propias": propias, "colaborativas": colaborativas}


def contar():
    nodos = _leer("MATCH (n) WHERE n:Usuario OR n:Prenda OR n:Look RETURN labels(n)[0] AS etiqueta, count(*) AS total")
    rels = _leer("MATCH ()-[r]->() RETURN type(r) AS tipo, count(*) AS total")
    return {"nodos": {f["etiqueta"]: f["total"] for f in nodos}, "relaciones": {f["tipo"]: f["total"] for f in rels}}
