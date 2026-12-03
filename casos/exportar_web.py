#!/usr/bin/env python3
"""
Exporta los resultados de un caso a datos livianos para el visor web.

Reconstruye el campo de temperatura 3D sobre la malla cartesiana original
(usando cellRegionAddressing de cada region), recorta alrededor del
edificio y lo cuantiza a uint8 (paso de 0.25 K) para cada hora del ultimo
dia simulado.

Uso:  python3 casos/exportar_web.py vivienda base
      python3 casos/exportar_web.py nave chapa_sola
Salida: docs/data/<caso>/{meta.json, datos.js} y docs/data/casos.{json,js}
"""
import json
import os
import re
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
from simtermica.malla import Malla  # noqa: E402
from simtermica.materiales import REVESTIMIENTOS  # noqa: E402
import nave_industrial  # noqa: E402
import vivienda_litoral  # noqa: E402

RAIZ = os.path.join(os.path.dirname(__file__), "..")
T0, DT = 10.0, 0.25          # cuantizacion: T[C] = T0 + DT * byte  (10..73.75 C)
# horarios que se muestran en 3D (las sondas guardan la curva completa)
HORAS_WEB = [9, 13, 16, 19]          # manana, mediodia, tarde, tardecita
MARGEN = dict(vivienda=(5.0, 5.0, -1.0, 2.0), nave=(6.0, 6.0, -1.0, 2.5))


def leer_lista(path, dtype):
    """Lee internalField (o labelList) de un archivo OpenFOAM ascii o binario."""
    raw = open(path, "rb").read()
    binario = b"format      binary" in raw[:2000] or b"format binary" in raw[:2000]
    if b"internalField" in raw:
        i = raw.index(b"internalField")
        if raw[i:i + 60].split()[1] == b"uniform":
            v = float(raw[i:i + 80].split()[2].rstrip(b";"))
            return v
        raw = raw[i:]
        m = re.search(rb"List<\w+>\s*(\d+)\s*\(", raw)
    else:
        j = raw.index(b"// * *")
        m = re.search(rb"\n(\d+)\s*\(", raw[j:])
        raw = raw[j:]
    n = int(m.group(1))
    s = m.end()
    if binario:
        return np.frombuffer(raw[s:s + n * np.dtype(dtype).itemsize], dtype=dtype)
    return np.array(raw[s:].split(b")")[0].split(), dtype=dtype)


def leer_sondas(caso, region, t_ini, paso=1800.0):
    """Curva del ultimo dia de las sondas de una region (cada `paso` s)."""
    import glob
    fs = sorted(glob.glob(os.path.join(caso, "postProcessing", f"sondas_{region}", "*", "*", "T")))
    if not fs:
        return None
    d = np.vstack([np.atleast_2d(np.loadtxt(f, comments="#")) for f in fs])
    d = d[(d[:, 0] >= t_ini - 1) & (d[:, 0] <= t_ini + 86400 + 1)]
    t = np.arange(t_ini, t_ini + 86400 + 1, paso)
    T = np.stack([np.interp(t, d[:, 0], d[:, j]) for j in range(1, d.shape[1])], 1) - 273.15
    return (t - t_ini) / 3600.0, T


def main():
    tipo, var = sys.argv[1], sys.argv[2]
    if tipo == "vivienda":
        cfg = vivienda_litoral.config(var)
        nombre = f"VivendaLitoral_Inercia_{var}"
        titulo = f"Vivienda litoral – variante {var}"
        mu, rm, te, rt = vivienda_litoral.VARIANTES[var]
        descripcion = f"Muros: {mu} + {rm} · Techo: {te} + {rt}"
    else:
        cfg = nave_industrial.config(var)
        nombre = f"NaveIndustrial_{var}"
        titulo = f"Nave industrial – variante {var}"
        si, re_, ri = nave_industrial.VARIANTES[var]
        descripcion = f"Cerramiento y cubierta: {si} · exterior {re_} · interior {ri}"
    caso = os.path.join(RAIZ, "Casos", nombre)
    m = Malla(cfg["dominio"], cfg["bbox"], cfg["cajas"],
              h_in=cfg.get("h_in", 0.25), h_out=cfg.get("h_out", 1.5))
    nx, ny, nz = m.nx, m.ny, m.nz

    # tiempos del ultimo dia
    dias = cfg["clima"]["dias"]
    t_ini = (dias - 1) * 86400
    disponibles = {float(d) for d in os.listdir(caso) if re.fullmatch(r"\d+(\.\d+)?", d)}
    tiempos = [t_ini + h * 3600.0 for h in HORAS_WEB if t_ini + h * 3600.0 in disponibles]
    print(f"{len(tiempos)} tiempos desde {tiempos[0]} hasta {tiempos[-1]}")

    regiones = [d for d in os.listdir(os.path.join(caso, "constant"))
                if os.path.isfile(os.path.join(caso, "constant", d, "polyMesh",
                                               "cellRegionAddressing"))]
    addr = {r: leer_lista(os.path.join(caso, "constant", r, "polyMesh",
                                       "cellRegionAddressing"), "<i4") for r in regiones}

    # recorte alrededor del edificio
    (bx0, bx1), (by0, by1), (bz0, bz1) = cfg["bbox"]
    mh, _, mzb, mzt = MARGEN[tipo]
    ix = np.nonzero((m.x[:-1] >= bx0 - mh - 1e-6) & (m.x[1:] <= bx1 + mh + 1e-6))[0]
    iy = np.nonzero((m.y[:-1] >= by0 - mh - 1e-6) & (m.y[1:] <= by1 + mh + 1e-6))[0]
    iz = np.nonzero((m.z[:-1] >= bz0 + mzb - 1e-6) & (m.z[1:] <= bz1 + mzt + 1e-6))[0]
    sl = (slice(iz[0], iz[-1] + 1), slice(iy[0], iy[-1] + 1), slice(ix[0], ix[-1] + 1))

    out = os.path.join(RAIZ, "docs", "data", nombre)
    os.makedirs(out, exist_ok=True)
    zon = m.zid[sl].astype(np.uint8)

    frames = []
    for t in tiempos:
        full = np.zeros(nx * ny * nz, dtype=np.float32)
        tn = f"{t:g}"
        for r in regiones:
            v = leer_lista(os.path.join(caso, tn, r, "T"), "<f8")
            full[addr[r]] = v
        T = full.reshape(nz, ny, nx)[sl] - 273.15
        q = np.clip(np.round((T - T0) / DT), 0, 255).astype(np.uint8)
        frames.append(q)
        print(f"  t={tn}  T {T.min():.1f} .. {T.max():.1f} C")

    reg = cfg["regiones"]
    zonas_info = []
    for z in m.zonas:
        if z == "aire":
            zonas_info.append(dict(nombre=z, solido=False))
            continue
        r = reg[z]
        zonas_info.append(dict(
            nombre=z, solido=True, sistema=r["sistema"],
            revestimiento=r.get("revest"),
            alfa=REVESTIMIENTOS[r["revest"]]["alfa"],
            eps=REVESTIMIENTOS[r["revest"]]["eps"],
            transparente=r.get("transparente", False)))
    sondas = []
    for region, pts in cfg.get("sondas", {}).items():
        serie = leer_sondas(caso, region, t_ini)
        for p in pts:
            j = len([s for s in sondas if s["region"] == region])
            sondas.append(dict(region=region, x=p[0], y=p[1], z=p[2], nombre=p[3],
                               serie=[] if serie is None else
                               [[round(h, 3), round(T, 2)] for h, T in zip(serie[0], serie[1][:, j])]))
    meta = dict(
        nombre=nombre, titulo=titulo, descripcion=descripcion, tipo=tipo, variante=var,
        x=m.x[ix[0]:ix[-1] + 2].round(4).tolist(),
        y=m.y[iy[0]:iy[-1] + 2].round(4).tolist(),
        z=m.z[iz[0]:iz[-1] + 2].round(4).tolist(),
        zonas=zonas_info,
        horas=[(t - t_ini) / 3600 for t in tiempos],
        T0=T0, dT=DT,
        clima=cfg["clima"], dia=cfg["sol"]["dia"], bbox=cfg["bbox"],
        latitud=-31.64, longitud=-60.67, meridiano=-45.0,
        sondas=sondas,
    )
    with open(os.path.join(out, "meta.json"), "w") as fh:
        json.dump(meta, fh)

    # misma informacion como script (permite abrir index.html sin servidor)
    import base64
    with open(os.path.join(out, "datos.js"), "w") as fh:
        fh.write("window.SIMDATA = window.SIMDATA || {};\n")
        fh.write(f"window.SIMDATA[{json.dumps(nombre)}] = {{\n  meta: {json.dumps(meta)},\n")
        fh.write(f'  zonas: "{base64.b64encode(zon.tobytes()).decode()}",\n')
        fh.write(f'  T: "{base64.b64encode(np.stack(frames).tobytes()).decode()}"\n}};\n')

    # indice de casos
    idx_path = os.path.join(RAIZ, "docs", "data", "casos.json")
    idx = json.load(open(idx_path)) if os.path.exists(idx_path) else []
    idx = [c for c in idx if c["id"] != nombre] + [dict(id=nombre, titulo=titulo)]
    idx.sort(key=lambda c: (not c["id"].startswith("Viv"), c["id"]))
    json.dump(idx, open(idx_path, "w"), indent=1)
    with open(os.path.join(RAIZ, "docs", "data", "casos.js"), "w") as fh:
        fh.write("window.SIMCASOS = " + json.dumps(idx, indent=1) + ";\n")
    tam = sum(os.path.getsize(os.path.join(out, f)) for f in os.listdir(out)) / 1e6
    print(f"exportado en {os.path.abspath(out)}  ({tam:.1f} MB, "
          f"{zon.shape[2]}x{zon.shape[1]}x{zon.shape[0]} celdas)")


if __name__ == "__main__":
    main()
