"""Redis: códigos OTP con expiración y caché de consultas con TTL e invalidación.

Claves utilizadas (visibles con redis-cli):
    otp:usuario:<id>            hash {codigo, intentos}   TTL = OTP_TTL_SEGUNDOS
    otp:bloqueo:usuario:<id>    string                    TTL = OTP_BLOQUEO_SEGUNDOS
    cache:rec:<id>:<prenda>     JSON (recomendaciones)    TTL = CACHE_RECOMENDACIONES_TTL
    cache:dash:<id>:resumen     JSON (dashboard)          TTL = CACHE_CONSULTAS_TTL
    metricas:cache:hit|miss     contadores
"""
import hmac
import json
import logging
import secrets

import redis
from django.conf import settings

logger = logging.getLogger("armario")

_cliente = None


class OtpBloqueado(Exception):
    def __init__(self, segundos):
        super().__init__(f"OTP bloqueado durante {segundos} s")
        self.segundos = segundos


def get_redis():
    global _cliente
    if _cliente is None:
        _cliente = redis.Redis.from_url(
            settings.REDIS_URL, decode_responses=True, socket_connect_timeout=2, socket_timeout=2
        )
    return _cliente


def ping():
    return bool(get_redis().ping())


# --------------------------------------------------------------------------- OTP
def _clave_otp(usuario_id):
    return f"otp:usuario:{usuario_id}"


def _clave_bloqueo(usuario_id):
    return f"otp:bloqueo:usuario:{usuario_id}"


def generar_otp(usuario_id):
    """Genera un código de 6 dígitos, lo guarda con TTL y lo devuelve."""
    r = get_redis()
    ttl_bloqueo = r.ttl(_clave_bloqueo(usuario_id))
    if ttl_bloqueo and ttl_bloqueo > 0:
        raise OtpBloqueado(ttl_bloqueo)
    codigo = f"{secrets.randbelow(1_000_000):06d}"
    clave = _clave_otp(usuario_id)
    r.delete(clave)
    r.hset(clave, mapping={"codigo": codigo, "intentos": 0})
    r.expire(clave, settings.OTP_TTL_SEGUNDOS)
    return codigo


def verificar_otp(usuario_id, codigo):
    """Devuelve (ok, motivo, intentos_restantes). Motivos: ok, expirado, incorrecto, bloqueado."""
    r = get_redis()
    ttl_bloqueo = r.ttl(_clave_bloqueo(usuario_id))
    if ttl_bloqueo and ttl_bloqueo > 0:
        return False, "bloqueado", 0
    clave = _clave_otp(usuario_id)
    datos = r.hgetall(clave)
    if not datos:
        return False, "expirado", 0
    if hmac.compare_digest(datos.get("codigo", ""), (codigo or "").strip()):
        r.delete(clave)  # un OTP solo se puede usar una vez
        return True, "ok", settings.OTP_MAX_INTENTOS
    intentos = r.hincrby(clave, "intentos", 1)
    if intentos >= settings.OTP_MAX_INTENTOS:
        r.delete(clave)
        r.set(_clave_bloqueo(usuario_id), 1, ex=settings.OTP_BLOQUEO_SEGUNDOS)
        return False, "bloqueado", 0
    return False, "incorrecto", settings.OTP_MAX_INTENTOS - intentos


def ttl_otp(usuario_id):
    return get_redis().ttl(_clave_otp(usuario_id))


# ------------------------------------------------------------------------- Caché
def clave_recomendacion(usuario_id, prenda_id):
    return f"cache:rec:{usuario_id}:{prenda_id}"


def clave_dashboard(usuario_id):
    return f"cache:dash:{usuario_id}:resumen"


def cache_get(clave):
    """Devuelve el objeto cacheado o None. Si Redis falla, la app sigue sin caché."""
    try:
        r = get_redis()
        valor = r.get(clave)
        if valor is None:
            r.incr("metricas:cache:miss")
            return None
        r.incr("metricas:cache:hit")
        return json.loads(valor)
    except redis.RedisError as exc:
        logger.warning("Redis no disponible (cache_get): %s", exc)
        return None


def cache_set(clave, valor, ttl):
    try:
        get_redis().set(clave, json.dumps(valor, default=str), ex=ttl)
    except redis.RedisError as exc:
        logger.warning("Redis no disponible (cache_set): %s", exc)


def cache_invalidar_usuario(usuario_id):
    """Invalida toda la caché de un usuario. Se llama al modificar sus datos."""
    try:
        r = get_redis()
        borradas = 0
        for clave in r.scan_iter(match=f"cache:*:{usuario_id}:*"):
            borradas += r.delete(clave)
        return borradas
    except redis.RedisError as exc:
        logger.warning("Redis no disponible (invalidar): %s", exc)
        return 0


def cache_vaciar():
    try:
        r = get_redis()
        return sum(r.delete(k) for k in r.scan_iter(match="cache:*"))
    except redis.RedisError:
        return 0


def metricas():
    r = get_redis()
    hits = int(r.get("metricas:cache:hit") or 0)
    miss = int(r.get("metricas:cache:miss") or 0)
    total = hits + miss
    claves_otp = sum(1 for _ in r.scan_iter(match="otp:usuario:*"))
    claves_cache = sum(1 for _ in r.scan_iter(match="cache:*"))
    return {
        "hits": hits,
        "misses": miss,
        "ratio": round(100 * hits / total, 1) if total else 0,
        "claves_otp": claves_otp,
        "claves_cache": claves_cache,
    }
