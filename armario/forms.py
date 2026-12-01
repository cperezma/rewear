from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User

from .constantes import TEMPORADAS, TIPOS
from .models import Look, Prenda


class RegistroForm(UserCreationForm):
    email = forms.EmailField(required=True, label="Correo electrónico")

    class Meta:
        model = User
        fields = ("username", "email", "password1", "password2")

    def clean_email(self):
        email = self.cleaned_data["email"].lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("Ya existe una cuenta con este correo.")
        return email

    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.cleaned_data["email"]
        if commit:
            user.save()
        return user


class OtpForm(forms.Form):
    codigo = forms.CharField(
        label="Código de verificación", min_length=6, max_length=6,
        widget=forms.TextInput(attrs={"inputmode": "numeric", "autocomplete": "one-time-code", "autofocus": True}),
    )

    def clean_codigo(self):
        codigo = self.cleaned_data["codigo"].strip()
        if not codigo.isdigit():
            raise forms.ValidationError("El código son 6 dígitos.")
        return codigo


class PrendaForm(forms.ModelForm):
    class Meta:
        model = Prenda
        fields = ("nombre", "tipo", "color", "temporada", "marca")


class FiltroPrendasForm(forms.Form):
    q = forms.CharField(required=False, label="Buscar")
    tipo = forms.ChoiceField(required=False, choices=[("", "Todos los tipos")] + TIPOS)
    temporada = forms.ChoiceField(required=False, choices=[("", "Todas las temporadas")] + TEMPORADAS)


class LookForm(forms.ModelForm):
    prendas = forms.ModelMultipleChoiceField(
        queryset=Prenda.objects.none(), widget=forms.CheckboxSelectMultiple, label="Prendas del look",
        error_messages={"required": "Elige al menos una prenda."},
    )

    class Meta:
        model = Look
        fields = ("nombre", "prendas", "favorito")

    def __init__(self, *args, usuario=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["prendas"].queryset = usuario.prendas.all()

    def clean_prendas(self):
        prendas = self.cleaned_data["prendas"]
        if len(prendas) < 2:
            raise forms.ValidationError("Un look necesita al menos dos prendas.")
        return prendas


class NotaForm(forms.Form):
    nota = forms.CharField(required=False, max_length=200, label="Nota")
