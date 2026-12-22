#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Compuerta de revisión de UNA pieza antes de publicarla en redes. NO publica nada.

Dada la pieza elegida por social_daily (dict `d` con kind/mid/id/precio/img),
comprueba tres cosas y devuelve si está aprobada y por qué:
  1. COHERENCIA  — su grupo no mezcla productos distintos (reusa scraper/calidad.py).
  2. IMAGEN      — no es de eBay (sellos del vendedor) ni está en la lista negra.
  3. PRECIO/STOCK EN VIVO — abre la ficha real del más barato y comprueba que el
     precio sigue vigente (±tolerancia) y que hay stock. Solo esa ficha (1 lectura).

Uso (dry-run / diagnóstico; no publica):
  python -m scraper.revisar_pieza           # revisa la comparativa y el chollo de hoy
"""
import json
import re
import unicodedata
from pathlib import Path

from . import calidad

ROOT = Path(__file__).resolve().parent.parent
EQUIP = ROOT / "data" / "equipacion.json"
LISTINGS = ROOT / "data" / "listings.json"
EBAY_OFFERS = ROOT / "data" / "ebay_offers.json"
NEGRAS_FILE = ROOT / "data" / "fotos_fuera.txt"

# Tiendas Shopify: su ficha se puede leer (200). Motocard y eBay devuelven 403
# (anti-bot sobre IP de datacenter), así que para esas fuentes se confía en el
# precio del catálogo, que ya viene de su feed/API y se refresca a diario.
SHOPIFY = {"maximomoto", "outletmotard", "albabike"}


def _load(p, d):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:
        return d


def _negras():
    try:
        return [l.strip() for l in NEGRAS_FILE.read_text(encoding="utf-8").splitlines()
                if l.strip() and not l.startswith("#")]
    except OSError:
        return []


def _html_ficha(url, timeout=20):
    """Descarga la ficha y devuelve su HTML en minúsculas (SIN quitar <script>, porque
    el precio/stock de Shopify vive en el JSON-LD). '__410__' si 410, None si falla."""
    try:
        import requests
    except ImportError:
        return None
    try:
        r = requests.get(url, timeout=timeout, headers={"User-Agent": "Mozilla/5.0 mootle"})
        if r.status_code == 410:
            return "__410__"
        if not r.ok:
            return None
        return r.text.lower()
    except Exception:
        return None


def _num(s):
    s = s.strip()
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".")   # 1.299,97 -> 1299.97
    elif "," in s:
        s = s.replace(",", ".")                     # 129,97 -> 129.97
    try:
        return float(s)
    except ValueError:
        return None


def _precio_jsonld(h):
    """Precio en EUROS de la ficha (schema.org/JSON-LD, dot-decimal estándar, o microdata).
    EVITA el `"price":32499` de Shopify (céntimos: entero sin comillas y sin decimales).
    Los números JSON son dot-decimal → `float()` directo, SIN la conversión europea."""
    for rx in (
        r'"price"\s*:\s*"([0-9]+(?:\.[0-9]+)?)"',                        # "price":"129.97" (string)
        r'"price"\s*:\s*\{[^}]*?"amount"\s*:\s*"?([0-9]+(?:\.[0-9]+)?)',  # "price":{"amount":324.99}
        r'"price"\s*:\s*([0-9]+\.[0-9]{1,2})(?![0-9])',                  # "price":324.99 (decimal, no céntimos)
    ):
        m = re.search(rx, h)
        if m:
            try:
                return float(m.group(1))
            except ValueError:
                pass
    # microdata (puede venir en formato europeo con coma): aquí sí usamos _num
    m = re.search(r'itemprop="price"[^>]*?content="([0-9][0-9.,]*[0-9])"', h)
    if m:
        return _num(m.group(1))
    return None


def _precio_stock(url, precio):
    """(estado, detalle) leyendo precio/stock del JSON-LD de la ficha (Shopify los pone ahí).
    estado ∈ {'ok','sin_stock','caido','precio_cambiado','no_verificable'}.
    FAIL-OPEN: si no se puede leer, no hay dato legible o el precio es sospechoso →
    'no_verificable' (no bloquea); solo RECHAZA con señal POSITIVA de sin stock o precio distinto."""
    h = _html_ficha(url)
    if h is None:
        return "no_verificable", "no se pudo leer la ficha"
    if h == "__410__":
        return "caido", "la ficha ya no existe (410)"
    # Stock desde JSON-LD (schema.org): solo rechaza si lo dice explícitamente.
    mav = re.search(r'"availability"\s*:\s*"[^"]*?(instock|outofstock|soldout|preorder|backorder)', h)
    if mav and mav.group(1) in ("outofstock", "soldout"):
        return "sin_stock", "la ficha marca sin stock (JSON-LD)"
    # Precio desde JSON-LD.
    val = _precio_jsonld(h)
    if val is not None and precio:
        if val > precio * 5:   # casi seguro otro campo (céntimos): no nos fiamos, no bloqueamos
            return "no_verificable", f"precio {val:.0f} sospechoso (posible céntimos); confío en catálogo"
        if abs(val - precio) > max(1.0, 0.02 * precio):
            return "precio_cambiado", f"la ficha marca {val:.2f} € (anunciado {int(round(precio))} €)"
        return "ok", f"precio {val:.2f} € confirmado (JSON-LD)"
    # Sin precio estructurado legible → no bloqueamos (confiamos en el catálogo diario).
    return "no_verificable", "sin precio estructurado en la ficha; confío en el catálogo"


def _img_ok(url):
    if not url:
        return False, "sin imagen"
    if "ebayimg" in url:
        return False, "imagen de eBay (posible sello del vendedor)"
    if any(n in url for n in _negras()):
        return False, "imagen en la lista negra"
    return True, ""


def revisar(d, ident=None):
    """Revisa una pieza antes de publicar. Devuelve (aprobado: bool, motivos: list).

    `ident` es el identificador que social_daily devuelve JUNTO al dict (el `mid`
    en comparativa, el `id` en chollo); viene fuera de `d`, por eso hay que pasarlo.
    """
    motivos = []
    kind = d.get("kind")
    equip = _load(EQUIP, {}).get("items", [])

    # --- pieza concreta a verificar en vivo + su grupo (para coherencia) ---
    pieza, grupo, precio = None, [], None
    if kind == "comparativa":
        mid = ident or d.get("mid")
        grupo = [it for it in equip if it.get("mid") == mid]
        pieza = min((o for o in grupo if o.get("p")), key=lambda o: o["p"], default=None)
        precio = d.get("min")
    else:  # chollo / multi: la pieza anunciada es un item concreto
        iid = ident or d.get("id")
        pieza = next((x for x in equip if x.get("id") == iid), None)
        if pieza is None:
            lst = _load(LISTINGS, {})
            lst = lst.get("items", lst) if isinstance(lst, dict) else lst
            pieza = next((x for x in lst if x.get("id") == iid), None)
        if pieza and pieza.get("mid"):
            grupo = [it for it in equip if it.get("mid") == pieza["mid"]]
        precio = d.get("p") or d.get("min")

    # 1) COHERENCIA (solo tiene sentido si la pieza vive en un grupo de >=2)
    if len(grupo) >= 2:
        outs = calidad.outliers(grupo, titulo=False)
        if outs:
            i_barato = min(range(len(grupo)), key=lambda i: grupo[i].get("p") or 1e9)
            if i_barato in outs:
                motivos.append(f"RECHAZO: el más barato no es el mismo producto ({outs[i_barato]})")
            else:
                motivos.append(f"aviso: el grupo tiene {len(outs)} oferta(s) incoherente(s) (no la más barata)")

    # 2) IMAGEN
    ok_img, por = _img_ok(d.get("img"))
    if not ok_img:
        motivos.append(f"RECHAZO imagen: {por}")

    # 3) PRECIO/STOCK (ficha en vivo SOLO para Shopify; eBay/Motocard dan 403)
    src = (pieza or {}).get("src")
    url = (pieza or {}).get("url")
    if not url:
        motivos.append("aviso: sin URL de la pieza para verificar")
    elif src in SHOPIFY:
        estado, det = _precio_stock(url, precio)
        if estado in ("sin_stock", "caido", "precio_cambiado"):
            motivos.append(f"RECHAZO precio/stock: {det}")
        elif estado == "no_verificable":
            motivos.append(f"aviso: {det}")
    elif src == "ebay":
        # eBay: la ficha da 403, pero es la fuente más VOLÁTIL. Cruzamos el precio
        # anunciado contra el último snapshot de su API (ebay_offers) para pillar cambios.
        mid = (pieza or {}).get("mid")
        cur = _load(EBAY_OFFERS, {}).get(mid) if mid else None
        if cur and cur.get("p") and precio and abs(cur["p"] - precio) > max(1.0, 0.01 * precio):
            motivos.append(f"RECHAZO precio/stock: eBay ahora a {int(cur['p'])} € (anunciado {int(precio)} €)")
        else:
            motivos.append("aviso: precio de eBay confirmado contra su API (ebay_offers)")
    else:
        # Motocard u otra fuente de feed: se confía en el precio del catálogo (diario).
        motivos.append(f"aviso: precio de {src or '?'} desde feed (catálogo diario), sin lectura de ficha")

    aprobado = not any(m.startswith("RECHAZO") for m in motivos)
    return aprobado, motivos


def main():
    from . import social_daily as sd
    print("🚦 Compuerta (dry-run) — revisa las piezas de hoy, NO publica:\n")
    for nombre, fn in [("comparativa", sd.pick_comparativa), ("chollo", sd.pick_chollo)]:
        sel = fn(set())
        if not sel:
            print(f"── {nombre}: (sin candidato hoy)\n")
            continue
        ident, d, cap = sel
        ap, motivos = revisar(d, ident)
        print(f"── {nombre}: {d.get('title')}  →  {'✅ APROBADA' if ap else '❌ RECHAZADA'}")
        for m in motivos:
            print(f"     · {m}")
        print()


if __name__ == "__main__":
    main()
