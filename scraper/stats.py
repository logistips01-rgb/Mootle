#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Panel de estadísticas de mootle.

Lee los contadores que escribe c.js en Firestore (proyecto guitle-d48d8,
colección "cm") y genera una página estática `estadisticas.html` con:
  - Visitas por día (y total del periodo)
  - De dónde entran (orígenes / referrers)
  - Tiendas más clicadas (enlaces patrocinados → por dónde se gana)
  - Páginas más vistas
  - Búsquedas más frecuentes

Las reglas de Firestore solo permiten SUMAR (no leer), así que para leer hace
falta la credencial de servicio del proyecto guitle-d48d8. Pásala por:
  - la variable de entorno GUITLE_SA con la ruta al JSON, o
  - GOOGLE_APPLICATION_CREDENTIALS, o
  - un archivo serviceAccount-guitle.json en esta carpeta.

Uso:
  python scraper/stats.py            # últimos 30 días
  python scraper/stats.py --dias 90  # últimos 90 días

La página es PRIVADA: no se sube al repo (está en .gitignore), la abres en tu
ordenador. (Si algún día la quieres en la web, se añade un paso en CI.)
"""
import os
import sys
import json
import datetime
from collections import defaultdict

import requests

PROJECT = "guitle-d48d8"
BASE = f"https://firestore.googleapis.com/v1/projects/{PROJECT}/databases/(default)/documents"
COL = "cm"


def localizar_credencial():
    for cand in (os.environ.get("GUITLE_SA"),
                 os.environ.get("GOOGLE_APPLICATION_CREDENTIALS"),
                 os.path.join(os.path.dirname(__file__), "..", "serviceAccount-guitle.json"),
                 "serviceAccount-guitle.json"):
        if cand and os.path.exists(cand):
            return cand
    return None


def token_de_servicio(sa_path):
    """Mínimo: firma un JWT con la clave de servicio y lo cambia por un token."""
    try:
        from google.oauth2 import service_account
        import google.auth.transport.requests as gtr
        creds = service_account.Credentials.from_service_account_file(
            sa_path, scopes=["https://www.googleapis.com/auth/datastore"])
        creds.refresh(gtr.Request())
        return creds.token
    except ImportError:
        sys.exit("Falta la librería google-auth. Instala con:  pip install google-auth")


def leer_contadores(token):
    """Descarga todos los documentos de la colección cm (paginado)."""
    docs = {}
    page_token = None
    while True:
        params = {"pageSize": 300}
        if page_token:
            params["pageToken"] = page_token
        r = requests.get(f"{BASE}/{COL}", params=params,
                         headers={"Authorization": f"Bearer {token}"}, timeout=30)
        if r.status_code == 403:
            sys.exit("403: la credencial no tiene permiso de lectura sobre guitle-d48d8. "
                     "Usa la clave de servicio del proyecto (no una restringida).")
        r.raise_for_status()
        data = r.json()
        for d in data.get("documents", []):
            doc_id = d["name"].rsplit("/", 1)[-1]
            n = int(d.get("fields", {}).get("n", {}).get("integerValue", 0))
            docs[doc_id] = n
        page_token = data.get("nextPageToken")
        if not page_token:
            break
    return docs


def agregar(docs, dias):
    """Parsea las claves AAAA-MM-DD_<tipo>... y agrega el periodo pedido."""
    hoy = datetime.date.today()
    desde = hoy - datetime.timedelta(days=dias - 1)
    por_dia = defaultdict(int)
    origenes = defaultdict(int)
    tiendas = defaultdict(int)
    paginas = defaultdict(int)
    busquedas = defaultdict(int)
    total = 0

    for clave, n in docs.items():
        if "_" not in clave:
            continue
        fecha_str, resto = clave.split("_", 1)
        try:
            fecha = datetime.date.fromisoformat(fecha_str)
        except ValueError:
            continue
        if fecha < desde or fecha > hoy:
            continue
        if resto == "v":
            por_dia[fecha_str] += n
            total += n
        elif resto.startswith("r_"):
            origenes[resto[2:]] += n
        elif resto.startswith("t_"):
            tiendas[resto[2:]] += n
        elif resto.startswith("p_buscar~"):
            busquedas[resto[len("p_buscar~"):]] += n
        elif resto.startswith("p_"):
            paginas[resto[2:]] += n

    return {
        "desde": desde.isoformat(), "hasta": hoy.isoformat(), "dias": dias,
        "total_visitas": total,
        "por_dia": dict(sorted(por_dia.items())),
        "origenes": dict(sorted(origenes.items(), key=lambda x: -x[1])),
        "tiendas": dict(sorted(tiendas.items(), key=lambda x: -x[1])),
        "paginas": dict(sorted(paginas.items(), key=lambda x: -x[1])),
        "busquedas": dict(sorted(busquedas.items(), key=lambda x: -x[1])),
    }


def barras(d, limite=12):
    if not d:
        return '<p class="vacio">— sin datos todavía —</p>'
    top = list(d.items())[:limite]
    maxv = max(v for _, v in top) or 1
    filas = []
    for k, v in top:
        pct = round(v / maxv * 100)
        filas.append(
            f'<div class="fila"><span class="et" title="{k}">{k}</span>'
            f'<span class="barra"><i style="width:{pct}%"></i></span>'
            f'<span class="val">{v}</span></div>')
    return "\n".join(filas)


def dias_barras(por_dia):
    if not por_dia:
        return '<p class="vacio">— sin datos todavía —</p>'
    maxv = max(por_dia.values()) or 1
    cols = []
    for fecha, v in por_dia.items():
        alt = round(v / maxv * 100)
        dd = fecha[8:10] + "/" + fecha[5:7]
        cols.append(f'<div class="col" title="{fecha}: {v}"><i style="height:{alt}%"></i>'
                    f'<span>{dd}</span></div>')
    return '<div class="dias">' + "".join(cols) + "</div>"


def generar_html(a):
    hoy = a["por_dia"].get(a["hasta"], 0)
    return f"""<!doctype html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>mootle · estadísticas</title>
<style>
 :root{{--bg:#14110e;--card:#1e1a16;--bd:#2d2620;--tx:#f4efe9;--dim:#a99e92;--ac:#e8590c}}
 *{{box-sizing:border-box}} body{{margin:0;background:var(--bg);color:var(--tx);
  font:15px/1.5 system-ui,sans-serif;padding:24px 16px;max-width:980px;margin:auto}}
 h1{{font-size:24px;margin:0 0 2px}} .sub{{color:var(--dim);margin:0 0 22px;font-size:13px}}
 .kpis{{display:flex;gap:14px;flex-wrap:wrap;margin-bottom:26px}}
 .kpi{{background:var(--card);border:1px solid var(--bd);border-radius:12px;padding:16px 20px;flex:1;min-width:150px}}
 .kpi b{{display:block;font-size:30px;color:var(--ac)}} .kpi span{{color:var(--dim);font-size:13px}}
 .card{{background:var(--card);border:1px solid var(--bd);border-radius:12px;padding:18px;margin-bottom:18px}}
 .card h2{{font-size:15px;margin:0 0 14px}}
 .fila{{display:flex;align-items:center;gap:10px;margin:6px 0;font-size:13px}}
 .fila .et{{width:40%;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;color:var(--dim)}}
 .fila .barra{{flex:1;background:#2a2320;border-radius:6px;height:14px;overflow:hidden}}
 .fila .barra i{{display:block;height:100%;background:var(--ac)}}
 .fila .val{{width:46px;text-align:right;font-variant-numeric:tabular-nums}}
 .dias{{display:flex;align-items:flex-end;gap:3px;height:140px}}
 .dias .col{{flex:1;display:flex;flex-direction:column;justify-content:flex-end;align-items:center;height:100%}}
 .dias .col i{{width:100%;max-width:22px;background:var(--ac);border-radius:3px 3px 0 0;min-height:2px}}
 .dias .col span{{font-size:9px;color:var(--dim);margin-top:4px;transform:rotate(-45deg)}}
 .vacio{{color:var(--dim);font-size:13px}}
 .foot{{color:var(--dim);font-size:12px;margin-top:18px;text-align:center}}
</style></head><body>
<h1>📊 mootle · estadísticas</h1>
<p class="sub">Periodo: {a['desde']} → {a['hasta']} ({a['dias']} días) · datos del contador propio (sin cookies)</p>
<div class="kpis">
 <div class="kpi"><b>{a['total_visitas']}</b><span>visitas en el periodo</span></div>
 <div class="kpi"><b>{hoy}</b><span>visitas hoy</span></div>
 <div class="kpi"><b>{sum(a['tiendas'].values())}</b><span>clics a tiendas</span></div>
</div>
<div class="card"><h2>📈 Visitas por día</h2>{dias_barras(a['por_dia'])}</div>
<div class="card"><h2>🔗 De dónde entran</h2>{barras(a['origenes'])}</div>
<div class="card"><h2>👆 Tiendas más clicadas (por dónde se gana)</h2>{barras(a['tiendas'])}</div>
<div class="card"><h2>📄 Páginas más vistas</h2>{barras(a['paginas'])}</div>
<div class="card"><h2>🔎 Búsquedas más frecuentes</h2>{barras(a['busquedas'])}</div>
<p class="foot">Generado con scraper/stats.py · página privada (no publicada)</p>
</body></html>"""


def main():
    dias = 30
    if "--dias" in sys.argv:
        try:
            dias = int(sys.argv[sys.argv.index("--dias") + 1])
        except (ValueError, IndexError):
            pass

    sa = localizar_credencial()
    if not sa:
        sys.exit("No encuentro la clave de servicio de guitle-d48d8.\n"
                 "Descárgala en Firebase Console → proyecto guitle-d48d8 → Configuración →\n"
                 "Cuentas de servicio → Generar clave privada, y guárdala como\n"
                 "serviceAccount-guitle.json (o pon su ruta en GUITLE_SA).")

    print(f"Leyendo contadores de {PROJECT}…")
    docs = leer_contadores(token_de_servicio(sa))
    a = agregar(docs, dias)

    out = os.path.join(os.path.dirname(__file__), "..", "estadisticas.html")
    with open(out, "w", encoding="utf-8") as f:
        f.write(generar_html(a))

    # Resumen por consola
    print(f"\n📊 {a['total_visitas']} visitas en {dias} días  ·  {sum(a['tiendas'].values())} clics a tiendas")
    print("De dónde entran:", ", ".join(f"{k} ({v})" for k, v in list(a["origenes"].items())[:5]) or "—")
    print("Tiendas top:     ", ", ".join(f"{k} ({v})" for k, v in list(a["tiendas"].items())[:5]) or "—")
    print(f"\n✅ Panel generado: {os.path.abspath(out)}  (ábrelo en el navegador)")


if __name__ == "__main__":
    main()
