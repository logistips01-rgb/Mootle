"""Publicación diaria de Instagram para @mootle_es.

Elige el contenido del día (según el día de la semana, o --kind), lo genera como
imagen 1080x1080 con la marca mootle a partir de datos reales, sube la imagen al
repo (se sirve en raw.githubusercontent) y la publica con su texto.

  Lun/Mié/Vie -> comparativa de equipación (varias tiendas)
  Mar/Jue     -> chollo del día (moto o equipación que ha bajado)
  Sáb/Dom     -> post de marca / notoriedad

Uso:
  python -m scraper.social_daily                 # elige por el día de hoy y publica
  python -m scraper.social_daily --kind comparativa
  python -m scraper.social_daily --dry           # genera la imagen, no publica ni commitea
"""
import argparse
import json
import statistics
import subprocess
import time
import urllib.request
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

from .equip import CAT_NAMES
from .revisar_pieza import revisar

ROOT = Path(__file__).resolve().parent.parent
LISTINGS = ROOT / "data" / "listings.json"
EQUIP = ROOT / "data" / "equipacion.json"
STATE = ROOT / "data" / "social_state.json"
OUTDIR = ROOT / "marketing" / "instagram" / "daily"
RAW = "https://raw.githubusercontent.com/logistips01-rgb/Mootle/main/marketing/instagram/daily/"

TAGS_MOTO = "#motos #motosdeocasion #segundamano #motos2manos #moteros #chollo #mootle"
TAGS_EQUIP = "#equipacionmoto #cascos #guantesmoto #chaquetamoto #moteros #comparador #mootle"

MARCA = [
    {"badge": "mootle", "title": "La misma moto está en 10 webs\ny a precios distintos.",
     "sub": "mootle las junta todas y te enseña la más barata.", "cta": "Gratis en mootle.es",
     "cap": "¿Buscando moto de ocasión? La misma moto está en decenas de webs y a precios distintos. "
            "mootle las junta todas y te enseña la más barata de un vistazo, con histórico de precios. "
            "Gratis y sin registro 👉 mootle.es\n\n" + TAGS_MOTO},
    {"badge": "mootle", "title": "¿Está cara o es chollo?",
     "sub": "Vemos el precio día a día para que lo sepas.", "cta": "mootle.es",
     "cap": "En mootle guardamos el histórico de precios de cada moto y cada producto de equipación, "
            "así sabes si lo que ves es un chollo de verdad o no. 👉 mootle.es\n\n" + TAGS_MOTO},
    {"badge": "equipación", "title": "No solo motos.\nTambién equipación.",
     "sub": "Cascos, guantes, chaquetas… comparados entre tiendas.", "cta": "mootle.es",
     "cap": "Cascos, guantes, chaquetas, botas… en mootle comparamos equipación de moto entre tiendas "
            "para que pilles el mejor precio. 👉 mootle.es\n\n" + TAGS_EQUIP},
]


def load(p, d):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return d


def _listings():
    L = load(LISTINGS, {})
    return L if isinstance(L, list) else L.get("items", [])


def _moto_img_ok(it):
    """Foto de moto usable en redes: absoluta y de la CDN de motos.net (las de algunos
    concesionarios son rutas relativas o con hotlink bloqueado y no cargan)."""
    u = it.get("img") or ""
    return u.startswith("http") and "mcdn.es" in u


def _nonebay_img(offers):
    """Mejor foto del producto: preferimos una de TIENDA, porque las ofertas de eBay a veces
    traen un banner del vendedor (logos de mensajería) en vez de la foto del artículo."""
    return (next((o.get("img") for o in offers if o.get("img") and o.get("src") != "ebay"), None)
            or next((o.get("img") for o in offers if o.get("img")), None))


def pick_comparativa(used):
    data = load(EQUIP, {})
    sources = data.get("sources", {})
    g = defaultdict(list)
    for it in data.get("items", []):
        if it.get("mid") and it.get("p"):
            g[it["mid"]].append(it)
    cand = []
    for mid, offs in g.items():
        shops = {o["src"] for o in offs}
        if len(shops) < 2 or mid in used:
            continue
        offs = sorted(offs, key=lambda o: o["p"])
        best = offs[0]
        # Descarta emparejamientos erróneos: si el más barato está muy por debajo de la
        # mediana del grupo (p. ej. un accesorio colado), el "desde X €" sería engañoso.
        med = statistics.median([o["p"] for o in offs])
        if best["p"] < 0.5 * med:
            continue
        img = _nonebay_img(offs)
        if not img:
            continue
        # una oferta por tienda (la más barata de cada una)
        per = {}
        for o in offs:
            if o["src"] not in per or o["p"] < per[o["src"]]["p"]:
                per[o["src"]] = o
        shoplist = sorted(per.values(), key=lambda o: o["p"])[:4]
        # En redes NO nombramos las tiendas (A/B/C, A = la más barata): sin publi gratis y
        # con intriga para que entren a mootle.es a ver dónde está. En la web sí se nombran.
        cand.append({"mid": mid, "n": len(shops), "spread": offs[-1]["p"] - best["p"],
                     "d": {"kind": "comparativa", "title": f'{best["mk"]} {best["md"]}'[:48],
                           "cat": CAT_NAMES.get(best["cat"], best["cat"]), "img": img,
                           "min": best["p"], "n": len(shops),
                           "shops": [{"name": f"Tienda {chr(65 + i)}", "p": o["p"]}
                                     for i, o in enumerate(shoplist)]}})
    if not cand:
        return None
    cand.sort(key=lambda c: (-c["n"], -c["spread"]))
    c = cand[0]
    cap = (f'🛡️ {c["d"]["title"]} — lo comparamos en {c["n"]} tiendas.\n'
           f'Desde {c["d"]["min"]} €. Mira todas las ofertas y el histórico de precios en mootle.es 👉\n\n'
           + TAGS_EQUIP)
    return c["mid"], c["d"], cap


def _backfill_modelos(state):
    """Rellena 'modelos' en entradas de log antiguas (anteriores a este registro) para que
    el dedupe por modelo funcione desde el primer día, sin esperar al rollout suave.

    Cada post de comparativa/chollo añade, en el mismo orden, una clave a used[kind] y una
    entrada al log; si las longitudes por kind cuadran se pueden alinear 1:1 y recuperar el
    modelo: en comparativa la clave YA es el mid; en chollo es el id de oferta, que se resuelve
    a su mid por el catálogo (o se deja tal cual si es una moto / oferta desaparecida). Si no
    cuadran (p.ej. used ya tope a 400), no se toca nada: se vuelve al rollout suave."""
    log = state.get("log", [])
    used = state.get("used", {})
    by_id = {it["id"]: it for it in load(EQUIP, {}).get("items", [])}
    for kind in ("comparativa", "chollo"):
        entries = [e for e in log if e.get("kind") == kind]
        keys = used.get(kind, [])
        if not keys or len(entries) != len(keys):
            continue  # no se puede alinear con seguridad
        for e, k in zip(entries, keys):
            if e.get("modelos"):
                continue
            if kind == "comparativa":
                e["modelos"] = [k]
            else:
                it = by_id.get(k)
                e["modelos"] = [it["mid"] if it and it.get("mid") else k]
    return state


# Tokens de color: el mid incluye el color del producto, así que "mismo modelo, otro color"
# da mids distintos. Para el dedupe los quitamos: "Mzone Imola 2PC" en negro, naranja o mono
# cuenta como el MISMO modelo y no se repite en el feed en pocos días.
_COLORES = {
    "negro", "negra", "negros", "negras", "blanco", "blanca", "blancos", "blancas",
    "rojo", "roja", "rojos", "rojas", "azul", "azules", "verde", "verdes",
    "amarillo", "amarilla", "gris", "grises", "naranja", "naranjas", "orange", "orang",
    "rosa", "rosas", "marron", "marrón", "beige", "dorado", "dorada", "plata", "plateado",
    "fluor", "fluo", "camo", "lila", "violeta", "celeste", "turquesa", "coral",
    "burdeos", "antracita", "arena", "khaki", "caqui", "crema", "vino", "oliva",
}


def _modelo_base(mid):
    """Clave de modelo sin color, para que las variantes de color no cuenten como
    productos distintos en el dedupe (p.ej. '...-imola-2pc-orang-mono' -> '...-imola-2pc-mono')."""
    if not mid:
        return mid
    toks = [t for t in str(mid).split("-") if t and t.lower() not in _COLORES]
    return "-".join(toks)


def _modelos_recientes(state, dias=18):
    """Modelos (mid de equipación, id de moto) ya publicados en los últimos `dias` días,
    como clave sin color. Sirve para no repetir el mismo modelo —ni otra variante de color—
    en poco tiempo. Entradas de log antiguas sin 'modelos' no aportan nada (rollout suave)."""
    corte = (date.today() - timedelta(days=dias)).isoformat()
    out = set()
    for e in state.get("log", []):
        if e.get("date", "") >= corte:
            for m in e.get("modelos", []):
                if m:
                    out.add(_modelo_base(m))
    return out


def pick_chollo(used, recientes=frozenset()):
    cand = []
    # motos que han bajado (pa -> p), filtrando bajadas absurdas
    for it in _listings():
        p, pa = it.get("p"), it.get("pa")
        if not (p and pa and pa > p and _moto_img_ok(it)) or it["id"] in used or _modelo_base(it["id"]) in recientes:
            continue
        if p < 800:
            continue
        pct = round((pa - p) * 100 / pa)
        if pct < 8 or pct > 50:
            continue
        t = (it.get("t") or f'{it.get("mk","")} {it.get("md","")}').strip()
        if it.get("y"):
            t = f'{t} {it["y"]}'
        shop = "motos.net" if it.get("src") == "motosnet" else (it.get("src") or "").replace("-", " ").title()
        cand.append({"id": it["id"], "save": pa - p, "pct": pct,
                     "d": {"kind": "chollo", "cat": "Moto de ocasión", "title": t[:46], "shop": shop,
                           "img": it["img"], "p": p, "was": pa, "save": pa - p, "pct": pct,
                           "modelo": it["id"]},
                     "tags": TAGS_MOTO})
    # equipación que ha bajado (p0 tachado o pa detectado)
    eqdata = load(EQUIP, {})
    eqsrc = eqdata.get("sources", {})
    _img_by_mid = defaultdict(list)
    for it in eqdata.get("items", []):
        _img_by_mid[it.get("mid")].append(it)
    for it in eqdata.get("items", []):
        p = it.get("p")
        ref = max(it.get("p0") or 0, it.get("pa") or 0)
        if not (p and ref > p and it.get("img")) or it.get("id") in used or _modelo_base(it.get("mid")) in recientes:
            continue
        if p < 40:
            continue
        pct = round((ref - p) * 100 / ref)
        if pct < 10 or pct > 55:
            continue
        shop = eqsrc.get(it["src"], {}).get("name", it["src"])
        cand.append({"id": it["id"], "save": ref - p, "pct": pct,
                     "d": {"kind": "chollo", "cat": CAT_NAMES.get(it["cat"], it["cat"]),
                           "title": f'{it["mk"]} {it["md"]}'[:46],
                           "img": _nonebay_img(_img_by_mid.get(it.get("mid"), [])) or it["img"], "shop": shop,
                           "p": p, "was": ref, "save": ref - p, "pct": pct,
                           "modelo": it.get("mid")},
                     "tags": TAGS_EQUIP})
    if not cand:
        return None
    cand.sort(key=lambda c: (-c["pct"], -c["save"]))
    c = cand[0]
    tienda = f' en {c["d"]["shop"]}' if c["d"].get("shop") else ""
    cap = (f'🔥 CHOLLO · {c["d"]["title"]}\n'
           f'Ha bajado a {c["d"]["p"]} € (antes {c["d"]["was"]} €, −{c["pct"]}%){tienda}. '
           f'Ficha e histórico en mootle.es 👉\n\n' + c["tags"])
    return c["id"], c["d"], cap


def pick_multi(used):
    """Post del multibuscador: una moto y una pieza de equipación, lado a lado."""
    # moto representativa con foto y precio en rango atractivo
    moto = None
    for it in sorted(_listings(), key=lambda i: i.get("p") or 0):
        if _moto_img_ok(it) and it.get("p") and 2500 <= it["p"] <= 9000:
            t = (it.get("t") or f'{it.get("mk","")} {it.get("md","")}').strip()
            if it.get("y"):
                t = f'{t} {it["y"]}'
            moto = {"img": it["img"], "name": t[:40], "price": it["p"]}
            break
    # equipación con foto: un casco de MOTO de marca, en rango atractivo (no bici/patinete)
    KNOWN = {"LS2", "MT", "MT Helmets", "Shoei", "AGV", "Shark", "HJC", "Nolan", "Scorpion",
             "Caberg", "Airoh", "Nexx", "Nzi", "NZI", "Bell", "Schuberth", "KYT", "Premier"}
    eq = None
    cascos = [it for it in load(EQUIP, {}).get("items", [])
              if it.get("img") and it.get("p") and it.get("cat") == "casco"
              and 80 <= it["p"] <= 400
              and not any(w in f'{it["mk"]} {it["md"]}'.lower() for w in ("biciclet", "bici", "patin"))]
    cascos.sort(key=lambda it: (it["mk"] not in KNOWN, it["p"]))
    if cascos:
        it = cascos[len(cascos) // 3]   # uno de gama media-baja, de marca
        eq = {"img": it["img"], "name": f'{it["mk"]} {it["md"]}'[:40], "price": it["p"]}
    if not moto or not eq:
        return None
    data = {"kind": "multi", "moto": moto, "equip": eq}
    cap = ("🔎 El multibuscador de mootle: busca MOTO y EQUIPACIÓN a la vez, en la misma pantalla.\n"
           "Encuentra tu próxima moto de ocasión y el casco, guantes o chaqueta al mejor precio "
           "sin saltar de web. 👉 mootle.es\n\n"
           "#motos #motosdeocasion #equipacionmoto #cascos #moteros #multibuscador #mootle")
    return f'multi-{date.today().isoformat()}', data, cap


def pick_marca(state):
    i = state.get("marca_i", 0) % len(MARCA)
    m = MARCA[i]
    state["marca_i"] = i + 1
    return f"marca-{i}", {"kind": "marca", "badge": m["badge"], "title": m["title"],
                          "sub": m["sub"], "cta": m["cta"]}, m["cap"]


def pick_top(used, recientes=frozenset()):
    """Los mejores chollos de equipación de la semana (para el reel 'Top chollos')."""
    eqdata = load(EQUIP, {})
    by_mid = defaultdict(list)
    for it in eqdata.get("items", []):
        by_mid[it.get("mid")].append(it)
    best = {}
    for it in eqdata.get("items", []):
        p = it.get("p")
        ref = max(it.get("p0") or 0, it.get("pa") or 0)
        if not (p and ref > p) or p < 40 or _modelo_base(it.get("mid")) in recientes:
            continue
        pct = round((ref - p) * 100 / ref)
        if pct < 20 or pct > 70:          # chollos de verdad, sin rebajas absurdas
            continue
        mid = it.get("mid")
        cur = best.get(mid)
        if cur is None or pct > cur["pct"]:
            img = _nonebay_img(by_mid.get(mid, [])) or it.get("img")
            if not img:
                continue
            best[mid] = {"mid": mid, "cat": it["cat"], "mk": it["mk"], "md": it["md"],
                         "p": p, "was": ref, "pct": pct, "img": img}
    cands = sorted(best.values(), key=lambda b: -b["pct"])
    if len(cands) < 3:
        return None
    picked, seen_cat, seen_mk, seen_pct = [], set(), set(), set()
    for b in cands:                        # 1ª pasada: marca, categoría Y % distintos (variedad)
        if b["cat"] not in seen_cat and b["mk"].lower() not in seen_mk and b["pct"] not in seen_pct:
            picked.append(b); seen_cat.add(b["cat"]); seen_mk.add(b["mk"].lower()); seen_pct.add(b["pct"])
        if len(picked) >= 5:
            break
    cats = {x["cat"] for x in picked}
    for b in cands:                        # 2ª: categoría nueva (marca ya puede repetir)
        if len(picked) >= 5:
            break
        if b not in picked and b["cat"] not in cats:
            picked.append(b); cats.add(b["cat"])
    for b in cands:                        # 3ª: rellenar con los de mayor descuento
        if len(picked) >= 5:
            break
        if b not in picked:
            picked.append(b)
    items = [{"img": b["img"], "cat": CAT_NAMES.get(b["cat"], b["cat"]),
              "title": f'{b["mk"]} {b["md"]}'[:40], "p": b["p"], "was": b["was"], "pct": b["pct"]}
             for b in picked[:5]]
    lines = "\n".join(f'• {x["title"]} — {x["p"]} € (−{x["pct"]}%)' for x in items)
    cap = ("🔥 TOP CHOLLOS DE LA SEMANA · equipación de moto\n\n" + lines +
           "\n\nTodos con precio e histórico de precios en 👉 mootle.es\n\n"
           "#equipacionmoto #cascos #guantesmoto #chaquetamoto #chollo #ofertas #moteros #mootle")
    key = "top-" + "-".join(b["mid"] for b in picked[:5])
    return key, {"kind": "top", "items": items, "modelos": [b["mid"] for b in picked[:5]]}, cap


def kind_for_today():
    wd = date.today().weekday()   # 0=lunes
    return ("comparativa" if wd in (0, 2, 4) else "chollo" if wd in (1, 3)
            else "top" if wd == 5 else "multi")   # sáb Top chollos, dom multibuscador


def render(data, out):
    OUTDIR.mkdir(parents=True, exist_ok=True)
    tmp = OUTDIR / "_data.json"
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    subprocess.run(["node", str(ROOT / "scraper" / "render_post.cjs"), str(tmp), str(out)], check=True)
    tmp.unlink(missing_ok=True)


def git_push(pngs):
    subprocess.run(["git", "add", *[str(p) for p in pngs]], cwd=ROOT, check=True)
    r = subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=ROOT)
    if r.returncode == 0:
        return
    subprocess.run(["git", "commit", "-q", "-m", f"social: post diario {date.today().isoformat()}"], cwd=ROOT, check=True)
    for attempt in range(5):
        if subprocess.run(["git", "push", "-q", "origin", "HEAD:main"], cwd=ROOT).returncode == 0:
            return
        subprocess.run(["git", "pull", "-q", "--rebase", "origin", "main"], cwd=ROOT)
    raise RuntimeError("no se pudo hacer push de la imagen")


def wait_url(url, tries=40):
    for _ in range(tries):
        try:
            req = urllib.request.Request(url, method="HEAD")
            if urllib.request.urlopen(req, timeout=15).status == 200:
                return True
        except Exception:
            pass
        time.sleep(5)
    return False


def _reel_from(payload, out_mp4, template):
    """Monta un Reel vertical con música libre a partir de `payload` (lo que recibe
    window.renderReel en la plantilla). Devuelve la línea de crédito de la música."""
    from . import musica_libre
    dj = OUTDIR / "_reel.json"
    dj.write_text(json.dumps(payload), encoding="utf-8")
    silent = OUTDIR / (out_mp4.stem + ".silent.mp4")
    subprocess.run(["node", str(ROOT / "scraper" / "render_reel.cjs"),
                    str(dj), str(silent), template], check=True)
    dj.unlink(missing_ok=True)
    credito = musica_libre.poner(silent, out_mp4)
    if credito:
        silent.unlink(missing_ok=True)
    else:
        silent.replace(out_mp4)   # sin música: al menos el vídeo (nunca un Reel sin pista)
    return credito


def build_reel(cardpng, out_mp4):
    """Convierte la tarjeta (PNG 1080x1080) en un Reel vertical con música (Ken Burns)."""
    return _reel_from({"image": "file://" + str(cardpng)}, out_mp4, "reel_card.html")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--kind", choices=["comparativa", "chollo", "marca", "multi", "top"])
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--force", action="store_true", help="publicar aunque ya se haya publicado hoy")
    args = ap.parse_args()

    state = load(STATE, {})
    used = state.setdefault("used", {})
    today = date.today().isoformat()
    if not args.dry and not args.force and any(e.get("date") == today for e in state.get("log", [])):
        print(f"Ya hay un post publicado hoy ({today}). Nada que hacer.")
        return
    kind = args.kind or kind_for_today()
    # Recupera los modelos de posts antiguos y no repite el mismo (ni otra variante) en ~18 días.
    _backfill_modelos(state)
    recientes = _modelos_recientes(state, 18)

    def elegir(exclude):
        if kind == "comparativa":
            return pick_comparativa(exclude)
        if kind == "chollo":
            return pick_chollo(exclude, recientes)
        if kind == "multi":
            return pick_multi(exclude)
        if kind == "top":
            return pick_top(exclude, recientes)
        return pick_marca(state)

    # Compuerta de revisión: para piezas de producto (comparativa/chollo) se valida la
    # pieza antes de publicar (coherencia + imagen + precio/stock en vivo). Si la rechaza,
    # se prueba la siguiente candidata; si ninguna pasa, ese día no se publica.
    # marca/multi/top no llevan una pieza única verificable, así que no pasan por el gate.
    exclude = set(used.get(kind, []))
    got = None
    for _ in range(6):
        sel = elegir(exclude)
        if not sel:
            break
        k, data, caption = sel
        if kind in ("comparativa", "chollo"):
            aprobado, motivos = revisar(data, k)
            if not aprobado:
                print(f"🚦 Compuerta: pieza RECHAZADA ({k}):")
                for m in motivos:
                    print("     ·", m)
                exclude.add(k)
                continue
            avisos = [m for m in motivos if not m.startswith("RECHAZO")]
            if avisos:
                print("🚦 Compuerta: aprobada con avisos — " + "; ".join(avisos))
        got = sel
        break
    if not got:
        print(f"🚦 Compuerta: ninguna pieza de '{kind}' aprobada hoy. Nada publicado.")
        return
    key, data, caption = got

    stamp = f'{date.today().isoformat()}-{kind}'
    reelmp4 = OUTDIR / f'{stamp}.mp4'

    # Instagram no pone música a imágenes: todo va como Reel con música libre.
    if kind == "top":
        # reel multi-slide animado (varios chollos), sin tarjeta intermedia
        assets = [reelmp4]
        credito = _reel_from(data, reelmp4, "reel_top.html")
    else:
        cardpng = OUTDIR / f'{stamp}.png'
        render(data, cardpng)
        print(f"Imagen generada: {cardpng}")
        assets = [cardpng, reelmp4]
        credito = build_reel(cardpng, reelmp4)
    if credito:
        caption = caption + "\n\n" + credito
    print(f"Reel generado: {reelmp4} · música: {credito or 'sin música'}")
    print(f"Texto:\n{caption}")
    if args.dry:
        return

    git_push(assets)
    url = RAW + f'{stamp}.mp4'
    if not wait_url(url):
        print(f"Aviso: el vídeo aún no responde en {url}; intento publicar igualmente.")
    from . import social
    res = social.publish_reel(url, caption)
    mid = res.get("id")
    perma = ""
    try:
        import os
        tok = os.environ["INSTAGRAM_TOKEN_MOOTLE"]
        with urllib.request.urlopen(f"https://graph.instagram.com/{mid}?fields=permalink&access_token={tok}", timeout=30) as r:
            perma = json.load(r).get("permalink", "")
    except Exception:
        pass

    if kind != "marca":
        used.setdefault(kind, []).append(key)
        used[kind] = used[kind][-400:]
    # Modelo(s) de producto de este post, para el dedupe por modelo de los próximos días.
    if kind == "comparativa":
        modelos_post = [key]
    elif kind == "chollo":
        modelos_post = [data["modelo"]] if data.get("modelo") else []
    elif kind == "top":
        modelos_post = data.get("modelos", [])
    else:
        modelos_post = []
    state.setdefault("log", []).append({"date": date.today().isoformat(), "kind": kind, "id": mid,
                                        "permalink": perma, "modelos": modelos_post})
    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    git_push([STATE])   # guardar el estado en el repo (dedupe entre ejecuciones)
    print(f"PUBLICADO ({kind}): {perma or mid}")


if __name__ == "__main__":
    main()
