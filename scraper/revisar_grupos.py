#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Detector de grupos de equipación incoherentes (productos distintos agrupados
bajo el mismo `mid`). Es el revisor de calidad que evita los "ahorros falsos"
en el catálogo y en los posts.

Señales de que un grupo mezcla productos:
  - CATEGORÍA distinta dentro del grupo (p. ej. botas + ropa interior).
  - El título de una oferta comparte MUY pocas palabras con el resto
    (colores/modelo que no casan → casco blanco vs casco carbono réplica).
  - EAN distinto (cuando está en el `id`) con títulos que no casan.
Y marca sobre todo los casos donde la oferta "rara" es además la más barata
(porque es la que crea el ahorro falso).

Uso:
  python -m scraper.revisar_grupos            # top 25 grupos sospechosos
  python -m scraper.revisar_grupos --todos    # todos, a data/_grupos_sospechosos.json
"""
import json
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EQUIP = ROOT / "data" / "equipacion.json"

# Palabras que NO distinguen un producto de otro (marca/categoría/relleno).
GENERICAS = {
    "de", "con", "para", "y", "el", "la", "los", "las", "en", "talla", "color",
    "moto", "casco", "cascos", "guante", "guantes", "bota", "botas", "chaqueta",
    "pantalon", "mono", "integral", "modular", "jet", "hombre", "mujer", "nino",
    "unisex", "new", "nuevo", "2024", "2025", "2026", "2027",
}

# Palabras que delatan OTRO tipo de producto (no la prenda/casco del grupo):
# ropa, merchandising, accesorios o recambios colados entre equipación.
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
    """Palabras significativas del título (colores, modelo…), sin marca/genéricas."""
    t = norm(it.get("t"))
    marca = norm(it.get("mk"))
    ws = set(re.findall(r"[a-z0-9]{2,}", t))
    ws -= set(re.findall(r"[a-z0-9]{2,}", marca))
    ws -= GENERICAS
    return ws


def ean_de(it):
    """EAN si el id lo lleva (tiendas Shopify: 'src:<13 dígitos>')."""
    m = re.search(r":(\d{12,14})$", str(it.get("id") or ""))
    return m.group(1) if m else None


def jaccard(a, b):
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def tipo_words(it):
    """Palabras del título que delatan otro tipo de producto (incl. 'ropa interior')."""
    t = norm(it.get("t"))
    found = set(re.findall(r"[a-z]{3,}", t)) & OTRO_TIPO
    if "ropa interior" in t:
        found.add("ropa interior")
    return found


def analizar(grupo):
    """Devuelve (outliers, ahorro_falso) para un grupo (lista de ofertas)."""
    if len(grupo) < 2:
        return [], 0
    toks = [tokens(it) for it in grupo]
    cat_modal = Counter(norm(it.get("cat")) for it in grupo).most_common(1)[0][0]
    # Palabras de "otro tipo" que son minoría en el grupo (oddball real).
    tw = [tipo_words(it) for it in grupo]
    cnt = Counter(w for s in tw for w in s)
    minoria = len(grupo) / 2

    outliers = []
    for i, it in enumerate(grupo):
        best = max((jaccard(toks[i], toks[j]) for j in range(len(grupo)) if j != i), default=0)
        cat_i = norm(it.get("cat"))
        raras = {w for w in tw[i] if cnt[w] < minoria}  # type-words que casi nadie más tiene
        motivo = None
        if cat_i != cat_modal:
            motivo = f"categoría distinta ({cat_i} vs {cat_modal})"
        elif raras:
            motivo = "otro tipo de producto (" + ", ".join(sorted(raras)) + ")"
        elif best < 0.1:
            # título sin casi nada en común con el resto (no solo redactado distinto)
            motivo = "título no casa con el grupo"
        if motivo:
            outliers.append((i, motivo))

    if not outliers:
        return [], 0
    precios = [it.get("p") or 1e9 for it in grupo]
    idx_out = {i for i, _ in outliers}
    limpio = [precios[i] for i in range(len(grupo)) if i not in idx_out] or precios
    ahorro_falso = round(min(limpio) - min(precios), 2)  # cuánto baja el precio por culpa del outlier
    return outliers, ahorro_falso


def main():
    todos = "--todos" in sys.argv
    data = json.load(open(EQUIP, encoding="utf-8"))
    grupos = defaultdict(list)
    for it in data["items"]:
        grupos[it.get("mid")].append(it)

    sospechosos = []
    for mid, g in grupos.items():
        outliers, ahorro = analizar(g)
        if outliers:
            sospechosos.append((ahorro, mid, g, outliers))

    sospechosos.sort(key=lambda x: -x[0])  # primero los de mayor ahorro falso

    print(f"\n🔎 {len(grupos)} grupos · {len(sospechosos)} con posible mezcla de productos\n")
    for ahorro, mid, g, outliers in sospechosos[: (len(sospechosos) if todos else 25)]:
        idx_out = {i for i, _ in outliers}
        print(f"── {mid}  (ahorro falso ~{ahorro} €)")
        for i, it in enumerate(g):
            mark = "  ⚠️ " if i in idx_out else "     "
            motivo = next((m for j, m in outliers if j == i), "")
            print(f"{mark}{it.get('src'):<11} {str(it.get('p')):>6} € · {str(it.get('t'))[:52]:<52} {('← ' + motivo) if motivo else ''}")
        print()

    if todos:
        out = ROOT / "data" / "_grupos_sospechosos.json"
        payload = [{"mid": mid, "ahorro_falso": a,
                    "ofertas": [{"src": it.get("src"), "p": it.get("p"), "t": it.get("t"),
                                 "outlier": i in {j for j, _ in outs}, } for i, it in enumerate(g)]}
                   for a, mid, g, outs in sospechosos]
        json.dump(payload, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print(f"💾 {len(sospechosos)} grupos sospechosos → {out}")


if __name__ == "__main__":
    main()
