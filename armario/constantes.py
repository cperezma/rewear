"""Constantes del dominio (sin dependencias de Django para poder reutilizarlas)."""

TIPOS = [
    ("camiseta", "Camiseta"),
    ("camisa", "Camisa"),
    ("jersey", "Jersey / sudadera"),
    ("pantalon", "Pantalón"),
    ("falda", "Falda"),
    ("vestido", "Vestido"),
    ("abrigo", "Abrigo"),
    ("calzado", "Calzado"),
    ("accesorio", "Accesorio"),
]

TEMPORADAS = [
    ("todo", "Todo el año"),
    ("verano", "Verano"),
    ("invierno", "Invierno"),
    ("entretiempo", "Entretiempo"),
]

TIPOS_EVENTO = ["uso_look", "uso_prenda", "consulta_look", "alta_prenda"]
ETIQUETAS_EVENTO = {
    "uso_look": "Look usado",
    "uso_prenda": "Prenda usada",
    "consulta_look": "Look consultado",
    "alta_prenda": "Prenda añadida",
}
