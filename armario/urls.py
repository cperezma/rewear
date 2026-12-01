from django.urls import path

from . import views

urlpatterns = [
    path("", views.inicio, name="inicio"),
    path("registro/", views.registro, name="registro"),
    path("login/", views.login_view, name="login"),
    path("login/verificar/", views.verificar_otp, name="verificar_otp"),
    path("login/reenviar/", views.reenviar_otp, name="reenviar_otp"),
    path("logout/", views.logout_view, name="logout"),
    path("armario/", views.armario, name="armario"),
    path("armario/nueva/", views.prenda_nueva, name="prenda_nueva"),
    path("armario/<int:pk>/editar/", views.prenda_editar, name="prenda_editar"),
    path("armario/<int:pk>/borrar/", views.prenda_borrar, name="prenda_borrar"),
    path("armario/<int:pk>/usar/", views.prenda_usar, name="prenda_usar"),
    path("looks/", views.looks, name="looks"),
    path("looks/nuevo/", views.look_nuevo, name="look_nuevo"),
    path("looks/<int:pk>/", views.look_detalle, name="look_detalle"),
    path("looks/<int:pk>/editar/", views.look_editar, name="look_editar"),
    path("looks/<int:pk>/borrar/", views.look_borrar, name="look_borrar"),
    path("looks/<int:pk>/favorito/", views.look_favorito, name="look_favorito"),
    path("looks/<int:pk>/usar/", views.look_usar, name="look_usar"),
    path("recomendaciones/", views.recomendaciones, name="recomendaciones"),
    path("historial/", views.historial, name="historial"),
    path("historial/vaciar/", views.historial_vaciar, name="historial_vaciar"),
    path("historial/<str:evento_id>/nota/", views.historial_nota, name="historial_nota"),
    path("historial/<str:evento_id>/eliminar/", views.historial_eliminar, name="historial_eliminar"),
    path("dashboard/", views.dashboard, name="dashboard"),
    path("panel/", views.panel, name="panel"),
    path("panel/reconstruir-grafo/", views.panel_reconstruir_grafo, name="panel_reconstruir_grafo"),
    path("panel/vaciar-cache/", views.panel_vaciar_cache, name="panel_vaciar_cache"),
    path("salud/", views.salud, name="salud"),
]
