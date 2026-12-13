#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Revisor diagnóstico de grupos de equipación incoherentes (productos distintos
agrupados bajo el mismo `mid`). Usa el núcleo de scraper/calidad.py.

Marca sobre todo los casos donde la oferta "rara" es además la más barata (porque
es la que crea el "ahorro falso").

Uso:
  python -m scraper.revisar_grupos            # top 25 grupos sospechosos
  python -m scraper.revisar_grupos --todos    # todos, a data/_grupos_sospechosos.json
"""
import json
import sys
from collections import defaultdict
from pathlib import Path

from .calidad import outliers

ROOT = Path(__file__).resolve().parent.parent
EQUIP = ROOT / "data" / "equipacion.json"


def ahorro_falso(grupo, idx_out):
    """Cuánto baja el precio del grupo por culpa de los outliers (ahorro inventado)."""
    precios = [it.get("p") or 1e9 for it in grupo]
    limpio = [precios[i] for i in range(len(grupo)) if i not in idx_out] or precios
    return round(min(limpio) - min(precios), 2)


def main():
    todos = "--todos" in sys.argv
    data = json.load(open(EQUIP, encoding="utf-8"))
    grupos = defaultdict(list)
    for it in data["items"]:
        grupos[it.get("mid")].append(it)

    sospechosos = []
    for mid, g in grupos.items():
        outs = outliers(g, titulo=True)
        if outs:
            sospechosos.append((ahorro_falso(g, set(outs)), mid, g, outs))

    sospechosos.sort(key=lambda x: -x[0])  # primero los de mayor ahorro falso
    print(f"\n🔎 {len(grupos)} grupos · {len(sospechosos)} con posible mezcla de productos\n")

    for ahorro, mid, g, outs in sospechosos[: (len(sospechosos) if todos else 25)]:
        print(f"── {mid}  (ahorro falso ~{ahorro} €)")
        for i, it in enumerate(g):
            mark = "  ⚠️ " if i in outs else "     "
            print(f"{mark}{it.get('src'):<11} {str(it.get('p')):>6} € · {str(it.get('t'))[:52]:<52} {('← ' + outs[i]) if i in outs else ''}")
        print()

    if todos:
        out = ROOT / "data" / "_grupos_sospechosos.json"
        payload = [{"mid": mid, "ahorro_falso": a,
                    "ofertas": [{"src": it.get("src"), "p": it.get("p"), "t": it.get("t"),
                                 "motivo": outs.get(i)} for i, it in enumerate(g)]}
                   for a, mid, g, outs in sospechosos]
        json.dump(payload, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print(f"💾 {len(sospechosos)} grupos sospechosos → {out}")


if __name__ == "__main__":
    main()
