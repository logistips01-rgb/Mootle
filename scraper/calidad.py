#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Núcleo de calidad de catálogo: detecta ofertas que NO pertenecen a su grupo
(productos distintos agrupados bajo el mismo `mid`). Lo usan tanto el revisor
diagnóstico (scraper/revisar_grupos.py) como el saneo de producción (equip.py).
"""
import re
import unicodedata
from collections import Counter

# Palabras que NO distinguen un producto de otro (marca/categoría/relleno).
GENERICAS = {
    "de", "con", "para", "y", "el", "la", "los", "las", "en", "talla", "color",
    "moto", "casco", "cascos", "guante", "guantes", "bota", "botas", "chaqueta",
    "pantalon", "mono", "integral", "modular", "jet", "hombre", "mujer", "nino",
    "unisex", "new", "nuevo", "2024", "2025", "2026", "2027",
}

# Palabras que delatan OTRO tipo de producto (ropa, merchandising, accesorios o
# recambios colados entre la equipación del grupo).
OTRO_TIPO = {
    "camiseta", "sudadera", "polo", "gorra", "dvd", "bluray", "poster", "cartel",
    "funda", "pegatina", "adhesivo", "sticker", "stickers", "llavero", "taza",
    "mug", "maqueta", "juguete", "calcetines", "calcetin", "recambio", "repuesto",
    "visera", "pantalla", "shirt", "tshirt", "cover", "libro", "revista",
}


def norm(s):
    s = unicodedata.normalize("NFD", str(s or "")).encode("ascii", "ignore").decode()
    return s.lower()


def tokens(it):
    """Palabras significativas del título (colores/modelo), sin marca ni genéricas."""
    ws = set(re.findall(r"[a-z0-9]{2,}", norm(it.get("t"))))
    ws -= set(re.findall(r"[a-z0-9]{2,}", norm(it.get("mk"))))
    return ws - GENERICAS


def tipo_words(it):
    """Palabras del título que delatan otro tipo de producto (incl. 'ropa interior')."""
    t = norm(it.get("t"))
    found = set(re.findall(r"[a-z]{3,}", t)) & OTRO_TIPO
    if "ropa interior" in t:
        found.add("ropa interior")
    return found


def jaccard(a, b):
    return len(a & b) / len(a | b) if a and b else 0.0


def outliers(grupo, titulo=True):
    """Devuelve {indice: motivo} de las ofertas que NO pertenecen al grupo.

    titulo=False usa solo señales de ALTA PRECISIÓN (otra categoría / otro tipo de
    producto) — apto para descartar en producción sin borrar ofertas legítimas.
    titulo=True añade la regla 'título no casa' (más recall, algún falso positivo),
    útil para el revisor diagnóstico.
    """
    if len(grupo) < 2:
        return {}
    cat_modal = Counter(norm(it.get("cat")) for it in grupo).most_common(1)[0][0]
    tw = [tipo_words(it) for it in grupo]
    cnt = Counter(w for s in tw for w in s)
    minoria = len(grupo) / 2
    toks = [tokens(it) for it in grupo] if titulo else None

    out = {}
    for i, it in enumerate(grupo):
        cat_i = norm(it.get("cat"))
        raras = {w for w in tw[i] if cnt[w] < minoria}  # type-words que casi nadie más tiene
        if cat_i != cat_modal:
            out[i] = f"categoría distinta ({cat_i} vs {cat_modal})"
        elif raras:
            out[i] = "otro tipo de producto (" + ", ".join(sorted(raras)) + ")"
        elif titulo:
            best = max((jaccard(toks[i], toks[j]) for j in range(len(grupo)) if j != i), default=0)
            if best < 0.1:
                out[i] = "título no casa con el grupo"
    return out
