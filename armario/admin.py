from django.contrib import admin

from .models import Look, Prenda


@admin.register(Prenda)
class PrendaAdmin(admin.ModelAdmin):
    list_display = ("nombre", "tipo", "color", "temporada", "usuario")
    list_filter = ("tipo", "temporada")
    search_fields = ("nombre", "color")


@admin.register(Look)
class LookAdmin(admin.ModelAdmin):
    list_display = ("nombre", "usuario", "favorito", "creado")
    filter_horizontal = ("prendas",)
