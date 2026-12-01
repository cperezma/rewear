from django.conf import settings
from django.db import transaction
from django.db.models.signals import m2m_changed, post_delete, post_save
from django.dispatch import receiver

from . import sincronizacion as sync
from .models import Look, Prenda


def _activa():
    return getattr(settings, "SINCRONIZACION_ACTIVA", True)


@receiver(post_save, sender=Prenda)
def al_guardar_prenda(sender, instance, created, **kwargs):
    if _activa():
        pid, creada = instance.pk, created
        transaction.on_commit(lambda: sync.prenda_guardada(pid, creada))


@receiver(post_delete, sender=Prenda)
def al_borrar_prenda(sender, instance, **kwargs):
    if _activa():
        pid, uid = instance.pk, instance.usuario_id
        transaction.on_commit(lambda: sync.prenda_borrada(pid, uid))


@receiver(post_save, sender=Look)
def al_guardar_look(sender, instance, **kwargs):
    if _activa():
        lid = instance.pk
        transaction.on_commit(lambda: sync.look_guardado(lid))


@receiver(post_delete, sender=Look)
def al_borrar_look(sender, instance, **kwargs):
    if _activa():
        lid, uid = instance.pk, instance.usuario_id
        transaction.on_commit(lambda: sync.look_borrado(lid, uid))


@receiver(m2m_changed, sender=Look.prendas.through)
def al_cambiar_prendas_de_look(sender, instance, action, reverse, pk_set, **kwargs):
    if not _activa() or action not in ("post_add", "post_remove", "post_clear"):
        return
    if not reverse:
        lid = instance.pk
        transaction.on_commit(lambda: sync.look_guardado(lid))
    elif pk_set:
        ids = list(pk_set)
        transaction.on_commit(lambda: [sync.look_guardado(i) for i in ids])
