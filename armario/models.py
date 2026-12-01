from django.contrib.auth.models import User
from django.db import models

from .constantes import TEMPORADAS, TIPOS


class Prenda(models.Model):
    usuario = models.ForeignKey(User, on_delete=models.CASCADE, related_name="prendas")
    nombre = models.CharField(max_length=80)
    tipo = models.CharField(max_length=20, choices=TIPOS)
    color = models.CharField(max_length=30)
    temporada = models.CharField(max_length=15, choices=TEMPORADAS, default="todo")
    marca = models.CharField(max_length=60, blank=True)
    creada = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["nombre"]

    def __str__(self):
        return f"{self.nombre} ({self.get_tipo_display()}, {self.color})"


class Look(models.Model):
    usuario = models.ForeignKey(User, on_delete=models.CASCADE, related_name="looks")
    nombre = models.CharField(max_length=80)
    prendas = models.ManyToManyField(Prenda, related_name="looks", blank=True)
    favorito = models.BooleanField(default=False)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-creado"]

    def __str__(self):
        return self.nombre
