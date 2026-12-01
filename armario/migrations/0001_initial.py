from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="Prenda",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("nombre", models.CharField(max_length=80)),
                ("tipo", models.CharField(choices=[('camiseta', 'Camiseta'), ('camisa', 'Camisa'), ('jersey', 'Jersey / sudadera'), ('pantalon', 'Pantalón'), ('falda', 'Falda'), ('vestido', 'Vestido'), ('abrigo', 'Abrigo'), ('calzado', 'Calzado'), ('accesorio', 'Accesorio')], max_length=20)),
                ("color", models.CharField(max_length=30)),
                ("temporada", models.CharField(choices=[('todo', 'Todo el año'), ('verano', 'Verano'), ('invierno', 'Invierno'), ('entretiempo', 'Entretiempo')], default="todo", max_length=15)),
                ("marca", models.CharField(blank=True, max_length=60)),
                ("creada", models.DateTimeField(auto_now_add=True)),
                ("usuario", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="prendas", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["nombre"]},
        ),
        migrations.CreateModel(
            name="Look",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("nombre", models.CharField(max_length=80)),
                ("favorito", models.BooleanField(default=False)),
                ("creado", models.DateTimeField(auto_now_add=True)),
                ("prendas", models.ManyToManyField(blank=True, related_name="looks", to="armario.prenda")),
                ("usuario", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="looks", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-creado"]},
        ),
    ]
