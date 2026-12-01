"""Pruebas unitarias. No necesitan Redis, MongoDB ni Neo4j: se sustituyen por dobles.

    python manage.py test
"""
from unittest import mock

from django.contrib.auth.models import User
from django.test import TestCase, override_settings

from .models import Look, Prenda
from .services import redis_service

SETTINGS_TEST = dict(
    SINCRONIZACION_ACTIVA=False,
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
    OTP_MOSTRAR_EN_PANTALLA=True,
    OTP_MAX_INTENTOS=3,
    OTP_TTL_SEGUNDOS=120,
)


class RedisFalso:
    """Doble mínimo de redis.Redis con los métodos que usa redis_service."""

    def __init__(self):
        self.datos, self.ttls = {}, {}

    def exists(self, k): return int(k in self.datos)
    def ttl(self, k): return self.ttls.get(k, -2) if k in self.datos else -2
    def delete(self, *ks): return sum(1 for k in ks if self.datos.pop(k, None) is not None)
    def hset(self, k, mapping=None): self.datos.setdefault(k, {}).update({a: str(b) for a, b in mapping.items()}); return 1
    def hgetall(self, k): return dict(self.datos.get(k, {})) if isinstance(self.datos.get(k), dict) else {}
    def hincrby(self, k, campo, n): self.datos[k][campo] = str(int(self.datos[k][campo]) + n); return int(self.datos[k][campo])
    def expire(self, k, s): self.ttls[k] = s; return True
    def set(self, k, v, ex=None): self.datos[k] = v; self.ttls[k] = ex; return True
    def get(self, k): return self.datos.get(k) if not isinstance(self.datos.get(k), dict) else None
    def incr(self, k): self.datos[k] = str(int(self.datos.get(k, 0)) + 1); return int(self.datos[k])
    def scan_iter(self, match="*"):
        import fnmatch
        return [k for k in list(self.datos) if fnmatch.fnmatch(k, match)]


@override_settings(**SETTINGS_TEST)
class OtpTests(TestCase):
    def setUp(self):
        self.r = RedisFalso()
        patcher = mock.patch.object(redis_service, "get_redis", return_value=self.r)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_otp_correcto_se_consume(self):
        codigo = redis_service.generar_otp(1)
        self.assertEqual(len(codigo), 6)
        self.assertEqual(self.r.ttls["otp:usuario:1"], 120)
        self.assertTrue(redis_service.verificar_otp(1, codigo)[0])
        # un OTP solo sirve una vez
        self.assertEqual(redis_service.verificar_otp(1, codigo)[1], "expirado")

    def test_otp_expirado(self):
        redis_service.generar_otp(1)
        self.r.delete("otp:usuario:1")  # lo que hace Redis al agotarse el TTL
        self.assertEqual(redis_service.verificar_otp(1, "000000")[1], "expirado")

    def test_bloqueo_tras_intentos_fallidos(self):
        codigo = redis_service.generar_otp(1)
        mala = "000000" if codigo != "000000" else "111111"
        self.assertEqual(redis_service.verificar_otp(1, mala)[1:], ("incorrecto", 2))
        self.assertEqual(redis_service.verificar_otp(1, mala)[1:], ("incorrecto", 1))
        self.assertEqual(redis_service.verificar_otp(1, mala)[1], "bloqueado")
        with self.assertRaises(redis_service.OtpBloqueado):
            redis_service.generar_otp(1)

    def test_cache_invalidacion_por_usuario(self):
        redis_service.cache_set("cache:dash:1:resumen", {"a": 1}, 60)
        redis_service.cache_set("cache:dash:2:resumen", {"a": 2}, 60)
        self.assertEqual(redis_service.cache_get("cache:dash:1:resumen"), {"a": 1})
        redis_service.cache_invalidar_usuario(1)
        self.assertIsNone(redis_service.cache_get("cache:dash:1:resumen"))
        self.assertEqual(redis_service.cache_get("cache:dash:2:resumen"), {"a": 2})


@override_settings(**SETTINGS_TEST)
class VistasTests(TestCase):
    def setUp(self):
        self.usuario = User.objects.create_user("ana", "ana@x.es", "clave-segura-123")
        self.r = RedisFalso()
        for objetivo in (mock.patch.object(redis_service, "get_redis", return_value=self.r),
                         mock.patch("armario.views.mongo_service"), mock.patch("armario.views.neo4j_service")):
            objetivo.start()
            self.addCleanup(objetivo.stop)

    def _entrar(self):
        self.client.post("/login/", {"username": "ana", "password": "clave-segura-123"})
        codigo = self.r.datos[f"otp:usuario:{self.usuario.id}"]["codigo"]
        return self.client.post("/login/verificar/", {"codigo": codigo})

    def test_acceso_protegido(self):
        self.assertEqual(self.client.get("/armario/").status_code, 302)

    def test_login_requiere_otp(self):
        resp = self.client.post("/login/", {"username": "ana", "password": "clave-segura-123"})
        self.assertRedirects(resp, "/login/verificar/")
        self.assertEqual(self.client.get("/armario/").status_code, 302)  # aún sin sesión
        self.assertEqual(self._entrar().status_code, 302)
        self.assertEqual(self.client.get("/armario/").status_code, 200)

    def test_crud_prenda_y_aislamiento_entre_usuarios(self):
        self._entrar()
        self.client.post("/armario/nueva/", {"nombre": "Camiseta", "tipo": "camiseta", "color": "blanco", "temporada": "todo"})
        prenda = Prenda.objects.get(nombre="Camiseta")
        self.assertEqual(prenda.usuario, self.usuario)
        otra = User.objects.create_user("otra", password="x-clave-123456")
        ajena = Prenda.objects.create(usuario=otra, nombre="Ajena", tipo="camiseta", color="rojo")
        self.assertEqual(self.client.post(f"/armario/{ajena.pk}/borrar/").status_code, 404)
        self.client.post(f"/armario/{prenda.pk}/borrar/")
        self.assertFalse(Prenda.objects.filter(pk=prenda.pk).exists())

    def test_look_necesita_dos_prendas(self):
        self._entrar()
        a = Prenda.objects.create(usuario=self.usuario, nombre="A", tipo="camiseta", color="x")
        b = Prenda.objects.create(usuario=self.usuario, nombre="B", tipo="pantalon", color="y")
        self.client.post("/looks/nuevo/", {"nombre": "Solo uno", "prendas": [a.pk]})
        self.assertEqual(Look.objects.count(), 0)
        self.client.post("/looks/nuevo/", {"nombre": "Pareja", "prendas": [a.pk, b.pk]})
        self.assertEqual(Look.objects.get().prendas.count(), 2)

    def test_salud_degradada_si_un_servicio_falla(self):
        with mock.patch("armario.views.redis_service.ping", side_effect=ConnectionError), \
             mock.patch("armario.views.mongo_service.ping", return_value=True), \
             mock.patch("armario.views.neo4j_service.ping", return_value=True):
            resp = self.client.get("/salud/")
        self.assertEqual(resp.status_code, 503)
        self.assertEqual(resp.json()["servicios"]["redis"], "error: ConnectionError")
