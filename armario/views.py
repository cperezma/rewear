import logging

import redis
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.models import User
from django.core.mail import send_mail
from django.db import connection
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from . import consultas, sincronizacion
from .constantes import ETIQUETAS_EVENTO, TIPOS_EVENTO
from .forms import FiltroPrendasForm, LookForm, NotaForm, OtpForm, PrendaForm, RegistroForm
from .models import Look, Prenda
from .services import mongo_service, neo4j_service, redis_service

logger = logging.getLogger("armario")


def _registrar(usuario, tipo, **kwargs):
    """Registra actividad en MongoDB e invalida el dashboard; un fallo no rompe la vista."""
    try:
        mongo_service.registrar_evento(usuario.id, tipo, **kwargs)
        redis_service.cache_invalidar_usuario(usuario.id)
    except Exception as exc:  # noqa: BLE001
        logger.warning("No se pudo registrar la actividad: %s", exc)


def _datos_prendas(prendas):
    return [{"id": p.id, "nombre": p.nombre, "tipo": p.tipo} for p in prendas]


# ------------------------------------------------------------------ autenticación
def registro(request):
    if request.user.is_authenticated:
        return redirect("inicio")
    form = RegistroForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Cuenta creada. Inicia sesión para continuar.")
        return redirect("login")
    return render(request, "armario/registro.html", {"form": form})


def login_view(request):
    """Paso 1: usuario y contraseña. Si son correctos, se genera un OTP en Redis."""
    if request.user.is_authenticated:
        return redirect("inicio")
    form = AuthenticationForm(request, data=request.POST or None)
    if request.method == "POST" and form.is_valid():
        usuario = form.get_user()
        try:
            codigo = redis_service.generar_otp(usuario.id)
        except redis_service.OtpBloqueado as exc:
            messages.error(request, f"Demasiados intentos. Vuelve a probar en {exc.segundos} segundos.")
            return render(request, "armario/login.html", {"form": form})
        except redis.RedisError:
            messages.error(request, "El servicio de verificación no está disponible. Inténtalo de nuevo en unos segundos.")
            return render(request, "armario/login.html", {"form": form})
        request.session["otp_usuario_id"] = usuario.id
        destino = request.GET.get("next", "")
        request.session["otp_next"] = destino if url_has_allowed_host_and_scheme(destino, allowed_hosts={request.get_host()}) else ""
        send_mail("Tu código de acceso a ReWear", f"Tu código es {codigo}. Caduca en {settings.OTP_TTL_SEGUNDOS} segundos.",
                  "no-reply@rewear.local", [usuario.email or f"{usuario.username}@rewear.local"])
        if settings.OTP_MOSTRAR_EN_PANTALLA:
            request.session["otp_demo"] = codigo
        return redirect("verificar_otp")
    return render(request, "armario/login.html", {"form": form})


def verificar_otp(request):
    """Paso 2: comprobar el código contra Redis (expira por TTL y se bloquea tras N fallos)."""
    usuario_id = request.session.get("otp_usuario_id")
    if not usuario_id:
        return redirect("login")
    usuario = get_object_or_404(User, pk=usuario_id)
    form = OtpForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            ok, motivo, restantes = redis_service.verificar_otp(usuario.id, form.cleaned_data["codigo"])
        except redis.RedisError:
            messages.error(request, "El servicio de verificación no está disponible.")
            return redirect("verificar_otp")
        if ok:
            destino = request.session.get("otp_next") or "inicio"
            login(request, usuario, backend="django.contrib.auth.backends.ModelBackend")
            for clave in ("otp_usuario_id", "otp_next", "otp_demo"):
                request.session.pop(clave, None)
            return redirect(destino)
        if motivo == "expirado":
            messages.error(request, "El código ha caducado. Solicita uno nuevo.")
        elif motivo == "bloqueado":
            messages.error(request, "Has agotado los intentos: el acceso queda bloqueado temporalmente.")
            for clave in ("otp_usuario_id", "otp_next", "otp_demo"):
                request.session.pop(clave, None)
            return redirect("login")
        else:
            messages.error(request, f"Código incorrecto. Te quedan {restantes} intento(s).")
        return redirect("verificar_otp")
    return render(request, "armario/verificar_otp.html", {
        "form": form, "usuario": usuario, "ttl": settings.OTP_TTL_SEGUNDOS,
        "codigo_demo": request.session.get("otp_demo") if settings.OTP_MOSTRAR_EN_PANTALLA else None,
    })


@require_POST
def reenviar_otp(request):
    usuario_id = request.session.get("otp_usuario_id")
    if not usuario_id:
        return redirect("login")
    try:
        codigo = redis_service.generar_otp(usuario_id)
        if settings.OTP_MOSTRAR_EN_PANTALLA:
            request.session["otp_demo"] = codigo
        messages.info(request, "Te hemos generado un código nuevo.")
    except redis_service.OtpBloqueado as exc:
        messages.error(request, f"Acceso bloqueado. Vuelve a probar en {exc.segundos} segundos.")
        return redirect("login")
    except redis.RedisError:
        messages.error(request, "El servicio de verificación no está disponible.")
    return redirect("verificar_otp")


@require_POST
def logout_view(request):
    logout(request)
    return redirect("login")


# ------------------------------------------------------------------------ inicio
@login_required
def inicio(request):
    try:
        recientes = mongo_service.listar_eventos(request.user.id, limite=5)
    except Exception as exc:  # noqa: BLE001
        logger.warning("MongoDB no disponible: %s", exc)
        recientes = []
    for e in recientes:
        e["etiqueta"] = ETIQUETAS_EVENTO.get(e["tipo"], e["tipo"])
    return render(request, "armario/inicio.html", {
        "total_prendas": request.user.prendas.count(),
        "total_looks": request.user.looks.count(),
        "recientes": recientes,
    })


# ----------------------------------------------------------------------- prendas
@login_required
def armario(request):
    filtro = FiltroPrendasForm(request.GET or None)
    prendas = request.user.prendas.all()
    if filtro.is_valid():
        d = filtro.cleaned_data
        if d["q"]:
            prendas = prendas.filter(nombre__icontains=d["q"])
        if d["tipo"]:
            prendas = prendas.filter(tipo=d["tipo"])
        if d["temporada"]:
            prendas = prendas.filter(temporada=d["temporada"])
    return render(request, "armario/armario.html", {"prendas": prendas, "filtro": filtro})


@login_required
def prenda_nueva(request):
    form = PrendaForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        prenda = form.save(commit=False)
        prenda.usuario = request.user
        prenda.save()
        _registrar(request.user, "alta_prenda", prendas=_datos_prendas([prenda]))
        messages.success(request, f"«{prenda.nombre}» añadida a tu armario.")
        return redirect("armario")
    return render(request, "armario/prenda_form.html", {"form": form, "titulo": "Nueva prenda"})


@login_required
def prenda_editar(request, pk):
    prenda = get_object_or_404(Prenda, pk=pk, usuario=request.user)
    form = PrendaForm(request.POST or None, instance=prenda)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Prenda actualizada.")
        return redirect("armario")
    return render(request, "armario/prenda_form.html", {"form": form, "titulo": "Editar prenda"})


@login_required
@require_POST
def prenda_borrar(request, pk):
    prenda = get_object_or_404(Prenda, pk=pk, usuario=request.user)
    nombre = prenda.nombre
    prenda.delete()
    messages.success(request, f"«{nombre}» eliminada.")
    return redirect("armario")


@login_required
@require_POST
def prenda_usar(request, pk):
    prenda = get_object_or_404(Prenda, pk=pk, usuario=request.user)
    _registrar(request.user, "uso_prenda", prendas=_datos_prendas([prenda]))
    messages.success(request, f"Registrado el uso de «{prenda.nombre}».")
    return redirect("armario")


# ------------------------------------------------------------------------- looks
@login_required
def looks(request):
    return render(request, "armario/looks.html", {"looks": request.user.looks.prefetch_related("prendas")})


@login_required
def look_nuevo(request):
    form = LookForm(request.POST or None, usuario=request.user)
    if request.method == "POST" and form.is_valid():
        look = form.save(commit=False)
        look.usuario = request.user
        look.save()
        form.save_m2m()
        messages.success(request, f"Look «{look.nombre}» creado.")
        return redirect("look_detalle", pk=look.pk)
    return render(request, "armario/look_form.html", {"form": form, "titulo": "Nuevo look"})


@login_required
def look_editar(request, pk):
    look = get_object_or_404(Look, pk=pk, usuario=request.user)
    form = LookForm(request.POST or None, instance=look, usuario=request.user)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Look actualizado.")
        return redirect("look_detalle", pk=look.pk)
    return render(request, "armario/look_form.html", {"form": form, "titulo": "Editar look"})


@login_required
def look_detalle(request, pk):
    look = get_object_or_404(Look.objects.prefetch_related("prendas"), pk=pk, usuario=request.user)
    _registrar(request.user, "consulta_look", prendas=_datos_prendas(look.prendas.all()),
               look={"id": look.id, "nombre": look.nombre})
    return render(request, "armario/look_detalle.html", {"look": look})


@login_required
@require_POST
def look_borrar(request, pk):
    look = get_object_or_404(Look, pk=pk, usuario=request.user)
    look.delete()
    messages.success(request, "Look eliminado.")
    return redirect("looks")


@login_required
@require_POST
def look_favorito(request, pk):
    look = get_object_or_404(Look, pk=pk, usuario=request.user)
    look.favorito = not look.favorito
    look.save(update_fields=["favorito"])
    if request.POST.get("volver") == "detalle":
        return redirect("look_detalle", pk=look.pk)
    return redirect("looks")


@login_required
@require_POST
def look_usar(request, pk):
    look = get_object_or_404(Look.objects.prefetch_related("prendas"), pk=pk, usuario=request.user)
    _registrar(request.user, "uso_look", prendas=_datos_prendas(look.prendas.all()),
               look={"id": look.id, "nombre": look.nombre}, nota=request.POST.get("nota", "")[:200])
    messages.success(request, f"Registrado el uso del look «{look.nombre}».")
    return redirect("look_detalle", pk=look.pk)


# --------------------------------------------------------------- recomendaciones
@login_required
def recomendaciones(request):
    prendas = request.user.prendas.all()
    seleccionada, resultado, origen, ms, error = None, None, None, None, None
    pid = request.GET.get("prenda")
    if pid and pid.isdigit():
        seleccionada = prendas.filter(pk=int(pid)).first()
    if seleccionada:
        try:
            resultado, origen, ms = consultas.obtener_recomendaciones(request.user, seleccionada)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Neo4j no disponible: %s", exc)
            error = "El servicio de recomendaciones no está disponible ahora mismo."
    return render(request, "armario/recomendaciones.html", {
        "prendas": prendas, "seleccionada": seleccionada, "resultado": resultado,
        "origen": origen, "ms": ms, "error": error,
    })


# ---------------------------------------------------------------------- historial
@login_required
def historial(request):
    tipo = request.GET.get("tipo", "")
    tipo = tipo if tipo in TIPOS_EVENTO else None
    error, eventos = None, []
    try:
        eventos = mongo_service.listar_eventos(request.user.id, tipo=tipo)
    except Exception as exc:  # noqa: BLE001
        logger.warning("MongoDB no disponible: %s", exc)
        error = "El historial no está disponible ahora mismo."
    for e in eventos:
        e["etiqueta"] = ETIQUETAS_EVENTO.get(e["tipo"], e["tipo"])
    return render(request, "armario/historial.html", {
        "eventos": eventos, "error": error, "tipo": tipo or "",
        "tipos": [(t, ETIQUETAS_EVENTO[t]) for t in TIPOS_EVENTO],
    })


@login_required
@require_POST
def historial_nota(request, evento_id):
    form = NotaForm(request.POST)
    if form.is_valid() and mongo_service.actualizar_nota(request.user.id, evento_id, form.cleaned_data["nota"]):
        messages.success(request, "Nota actualizada.")
    else:
        messages.error(request, "No se pudo actualizar la nota.")
    return redirect("historial")


@login_required
@require_POST
def historial_eliminar(request, evento_id):
    if mongo_service.eliminar_evento(request.user.id, evento_id):
        redis_service.cache_invalidar_usuario(request.user.id)
        messages.success(request, "Evento eliminado.")
    else:
        messages.error(request, "No se encontró el evento.")
    return redirect("historial")


@login_required
@require_POST
def historial_vaciar(request):
    borrados = mongo_service.eliminar_eventos_usuario(request.user.id)
    redis_service.cache_invalidar_usuario(request.user.id)
    messages.success(request, f"Historial vaciado ({borrados} eventos).")
    return redirect("historial")


# ----------------------------------------------------------------------- dashboard
@login_required
def dashboard(request):
    try:
        datos, origen, ms = consultas.obtener_dashboard(request.user)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Dashboard no disponible: %s", exc)
        return render(request, "armario/dashboard.html", {"error": "Las estadísticas no están disponibles ahora mismo."})
    maximo = max([d["eventos"] for d in datos["actividad_por_dia"]] or [1])
    for d in datos["actividad_por_dia"]:
        d["porcentaje"] = round(100 * d["eventos"] / maximo)
    return render(request, "armario/dashboard.html", {"datos": datos, "origen": origen, "ms": round(ms, 2)})


# ------------------------------------------------------------------ administración
def _es_staff(user):
    return user.is_authenticated and user.is_staff


@user_passes_test(_es_staff, login_url="login")
def panel(request):
    estado = {}
    for nombre, funcion in (("redis", redis_service.metricas), ("neo4j", neo4j_service.contar)):
        try:
            estado[nombre] = funcion()
        except Exception as exc:  # noqa: BLE001
            estado[nombre] = {"error": str(exc)}
    try:
        mongo = {
            "total": mongo_service.total_eventos(),
            "por_tipo": [{**t, "etiqueta": ETIQUETAS_EVENTO.get(t["tipo"], t["tipo"])} for t in mongo_service.eventos_por_tipo()],
            "activos": [
                {"usuario": User.objects.filter(pk=u["usuario_id"]).values_list("username", flat=True).first() or u["usuario_id"],
                 "eventos": u["eventos"]}
                for u in mongo_service.usuarios_mas_activos()
            ],
        }
    except Exception as exc:  # noqa: BLE001
        mongo = {"error": str(exc)}
    sql = {"usuarios": User.objects.count(), "prendas": Prenda.objects.count(), "looks": Look.objects.count()}
    return render(request, "armario/panel.html", {"redis": estado["redis"], "neo4j": estado["neo4j"], "mongo": mongo, "sql": sql})


@user_passes_test(_es_staff, login_url="login")
@require_POST
def panel_reconstruir_grafo(request):
    try:
        resumen = sincronizacion.reconstruir_grafo()
        messages.success(request, f"Grafo reconstruido desde SQL: {resumen['nodos']}.")
    except Exception as exc:  # noqa: BLE001
        messages.error(request, f"No se pudo reconstruir el grafo: {exc}")
    return redirect("panel")


@user_passes_test(_es_staff, login_url="login")
@require_POST
def panel_vaciar_cache(request):
    messages.success(request, f"Caché vaciada ({redis_service.cache_vaciar()} claves).")
    return redirect("panel")


# ---------------------------------------------------------------------------- salud
def salud(request):
    """Comprueba SQL, Redis, MongoDB y Neo4j (lo usa el healthcheck de Docker)."""
    comprobaciones = {
        "sql": lambda: connection.cursor().execute("SELECT 1"),
        "redis": redis_service.ping,
        "mongodb": mongo_service.ping,
        "neo4j": neo4j_service.ping,
    }
    estado = {}
    for nombre, funcion in comprobaciones.items():
        try:
            funcion()
            estado[nombre] = "ok"
        except Exception as exc:  # noqa: BLE001
            estado[nombre] = f"error: {exc.__class__.__name__}"
    todo_ok = all(v == "ok" for v in estado.values())
    return JsonResponse({"estado": "ok" if todo_ok else "degradado", "servicios": estado}, status=200 if todo_ok else 503)
