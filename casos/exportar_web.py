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


# ---------------------------------------------------------------- flujos
GRUPOS = {            # region (sin sufijo de capa E/M/I) -> nombre en el visor
    "cubierta": "Cubierta", "cerram": "Cerramientos", "zocalo": "Zócalo",
    "lucernarios": "Lucernarios", "portones": "Portones", "platea": "Platea (piso)",
    "maquinas": "Máquinas", "muro": "Muros exteriores", "losa": "Techo (losa)",
    "vidrios": "Ventanas", "piso": "Piso",
}
OF = "source /usr/lib/openfoam/openfoam2406/etc/bashrc > /dev/null 2>&1"


def _campo_borde(path, patch):
    """Valores de un patch en el boundaryField de un campo (ascii o binario)."""
    raw = open(path, "rb").read()
    binario = b"format      binary" in raw[:2000]
    i = raw.find(b"\n    " + patch.encode() + b"\n", raw.index(b"boundaryField"))
    if i < 0:                       # la region no toca el aire
        return None
    m = re.compile(rb"(value\s+nonuniform\s+List<(\w+)>\s*(\d+)\s*\()|(value\s+uniform)|(\n    \})").search(raw, i)
    if not m or not m.group(1):
        return None
    tipo, n = m.group(2), int(m.group(3))
    nc = 3 if tipo == b"vector" else 1
    if binario:
        return np.frombuffer(raw[m.end():m.end() + 8 * n * nc], "<f8").reshape(n, nc).squeeze()
    body = raw[m.end():].decode("latin1")
    if nc == 3:
        return np.array(re.sub(r"[()]", " ", body[:n * 80]).split()[:3 * n], float).reshape(n, 3)
    return np.array(body.split(")")[0].split(), float)[:n]


def _postprocesar(caso, tiempos):
    """wallHeatFlux (y centros de cara) en ascii para los tiempos dados."""
    import shutil
    import subprocess
    falta = [t for t in tiempos if not os.path.exists(os.path.join(caso, f"{t:g}", "aire", "wallHeatFlux"))]
    if not falta and os.path.exists(os.path.join(caso, f"{tiempos[0]:g}", "aire", "C")):
        return
    cd = os.path.join(caso, "system", "controlDict")
    shutil.copy(cd, cd + ".bak")
    try:
        txt = open(cd).read()
        open(cd, "w").write(re.sub(r"writeFormat\s+binary;", "writeFormat     ascii;", txt))
        rango = f"{min(falta or tiempos):g}:{max(falta or tiempos):g}"
        subprocess.run(["bash", "-c", f"{OF}; cd '{caso}' && "
                        f"chtMultiRegionFoam -postProcess -region aire -time '{rango}' -func wallHeatFlux"
                        f" > log.wallHeatFlux 2>&1 && postProcess -region aire -time {tiempos[0]:g}"
                        f" -func writeCellCentres > log.writeCellCentres 2>&1"], check=True)
    finally:
        shutil.move(cd + ".bak", cd)


def flujos(caso, cfg, t_ini):
    """Calor que cada elemento entrega al interior [kW], cada hora del ultimo dia.

    wallHeatFlux > 0: calor que sale de la superficie hacia el aire interior
    (conveccion + radiacion neta). Solo caras dentro de las cajas `interior`.
    """
    tiempos = [t_ini + h * 3600.0 for h in range(25)]
    tiempos = [t for t in tiempos if os.path.isdir(os.path.join(caso, f"{t:g}"))]
    _postprocesar(caso, tiempos)
    d0 = os.path.join(caso, f"{tiempos[0]:g}", "aire")
    cajas = [(np.array(a) - 0.05, np.array(b) + 0.05) for a, b in cfg["interior"]]
    grupos, todas = {}, []
    for z in cfg["regiones"]:
        C = _campo_borde(os.path.join(d0, "C"), f"aire_to_{z}")
        if C is None:
            continue
        sel = np.zeros(len(C), bool)
        for a, b in cajas:
            sel |= np.all((C >= a) & (C <= b), axis=1)
        if not sel.any():
            continue
        todas.append((z, sel))
        base = z[:-1] if z[-1] in "EMI" and z[:-1] in GRUPOS else z
        if base in GRUPOS:
            grupos.setdefault(GRUPOS[base], []).append((z, sel))
    # areas de cara: magSf no se escribe; se usa la grilla (caras alineadas)
    areas = {}
    m = Malla(cfg["dominio"], cfg["bbox"], cfg["cajas"],
              h_in=cfg.get("h_in", 0.25), h_out=cfg.get("h_out", 1.5))
    def area_caras(C):
        out = np.empty(len(C))
        for k, (px, py, pz) in enumerate(C):
            dx = [np.abs(g - v).min() for g, v in ((m.x, px), (m.y, py), (m.z, pz))]
            eje = int(np.argmin(dx))          # la cara es normal al eje sobre una linea de grilla
            L = []
            for d, (g, v) in enumerate(((m.x, px), (m.y, py), (m.z, pz))):
                if d == eje:
                    continue
                i = np.clip(np.searchsorted(g, v) - 1, 0, len(g) - 2)
                L.append(g[i + 1] - g[i])
            out[k] = L[0] * L[1]
        return out
    def integral(campo, z, sel, t):
        if z not in areas:
            areas[z] = area_caras(_campo_borde(os.path.join(d0, "C"), f"aire_to_{z}"))
        v = _campo_borde(os.path.join(caso, f"{t:g}", "aire", campo), f"aire_to_{z}")
        return 0.0 if v is None else float((v[sel] * areas[z][sel]).sum())
    # calor que cada superficie interior entrega por conveccion + IR
    # (= wallHeatFlux + sol absorbido; el sol transmitido se cuenta aparte)
    series = {}
    for nombre, lst in grupos.items():
        series[nombre] = [round(sum(integral("wallHeatFlux", z, sel, t) + integral("qprimaryRad_0", z, sel, t)
                                    for z, sel in lst) / 1000.0, 3) for t in tiempos]
    sol = [round(sum(integral("qprimaryRad_0", z, sel, t) for z, sel in todas) / 1000.0, 3) for t in tiempos]
    if max(sol) > 0.5:
        series["Sol por " + ("lucernarios y ventanas" if "lucernarios" in cfg["regiones"] else "ventanas")] = sol
    horas = [(t - t_ini) / 3600.0 for t in tiempos]
    return dict(horas=horas, series=series)


# ---------------------------------------------------------------- T radiante
def _tabla_borde(caso, patch):
    s = open(os.path.join(caso, "0.orig", "aire", "T")).read()
    i = s.index("\n    " + patch)
    blk = s[i:s.index("}", s.index("table", i))]
    par = np.array(re.findall(r"\(\s*([-\d.eE+]+)\s+([-\d.eE+]+)\s*\)", blk), float)
    return par[:, 0], par[:, 1]


def temperaturas_cara(caso, t, m, regiones, d0):
    """T [C] de las caras aire-solido sobre la grilla: Fx (nz,ny,nx+1), Fy, Fz."""
    F = [np.full((m.nz, m.ny, m.nx + 1), np.nan, np.float32),
         np.full((m.nz, m.ny + 1, m.nx), np.nan, np.float32),
         np.full((m.nz + 1, m.ny, m.nx), np.nan, np.float32)]
    lin = (m.x, m.y, m.z)
    for z in regiones:
        C = _campo_borde(os.path.join(d0, "C"), f"aire_to_{z}")
        T = _campo_borde(os.path.join(caso, f"{t:g}", "aire", "T"), f"aire_to_{z}")
        if C is None or T is None:
            continue
        C = np.atleast_2d(C)
        dist, cel, lnea = [], [], []
        for d in range(3):
            g = lin[d]
            ii = np.clip(np.searchsorted(g, C[:, d]), 1, len(g) - 1)
            near = np.where(np.abs(g[ii] - C[:, d]) < np.abs(g[ii - 1] - C[:, d]), ii, ii - 1)
            dist.append(np.abs(g[near] - C[:, d])); lnea.append(near)
            cel.append(np.clip(np.searchsorted(g, C[:, d]) - 1, 0, len(g) - 2))
        eje = np.argmin(np.stack(dist, 1), 1)
        for d in range(3):
            q = eje == d
            idx = [cel[0][q], cel[1][q], cel[2][q]]
            idx[d] = lnea[d][q]
            F[d][idx[2], idx[1], idx[0]] = T[q] - 273.15
    return F


def t_radiante(Tc, m, aire, z_p, ix, iy, T_cielo, T_amb, F=None, eps=None, n_rayos=160):
    """Temperatura radiante media [C] en un plano horizontal z = z_p.

    Para cada centro de celda de aire del plano se lanzan rayos en todas las
    direcciones (esfera, pesos iguales); cada rayo toma la temperatura de la
    primera celda solida que encuentra (superficie negra), del cielo si sale
    por arriba o del ambiente si sale por los lados.
    Superficies grises: lo que refleja una superficie de emisividad e se
    aproxima por el mismo entorno, de modo que Trm^4 = sum(e T^4) / sum(e)
    (una chapa con foil, e = 0.05, casi no "se ve" aunque este caliente).
    No incluye el sol directo sobre la persona.
    """
    k = np.searchsorted(m.z, z_p) - 1
    xc = 0.5 * (m.x[1:] + m.x[:-1]); yc = 0.5 * (m.y[1:] + m.y[:-1])
    J, I = np.meshgrid(iy, ix, indexing="ij")
    ok = m.zid[k, J, I] == aire
    px0, py0 = xc[I[ok]], yc[J[ok]]
    # direcciones (espiral de Fibonacci)
    g = np.arange(n_rayos) + 0.5
    cz = 1 - 2 * g / n_rayos; r = np.sqrt(1 - cz ** 2); ph = np.pi * (1 + 5 ** 0.5) * g
    D = np.stack([r * np.cos(ph), r * np.sin(ph), cz], 1)
    P = len(px0)
    ox = np.repeat(px0, n_rayos); oy = np.repeat(py0, n_rayos); oz = np.full(P * n_rayos, z_p)
    dx = np.tile(D[:, 0], P); dy = np.tile(D[:, 1], P); dz = np.tile(D[:, 2], P)
    T4 = np.zeros(P * n_rayos)
    W = np.ones(P * n_rayos)
    act = np.arange(P * n_rayos)
    pi_ = np.searchsorted(m.x, ox) - 1; pj_ = np.searchsorted(m.y, oy) - 1
    pk_ = np.full(P * n_rayos, k)
    s = np.full(P * n_rayos, 0.02)
    while act.size:
        ss = s[act]
        X = ox[act] + dx[act] * ss; Y = oy[act] + dy[act] * ss; Z = oz[act] + dz[act] * ss
        arriba = Z >= m.z[-1]
        lado = (X <= m.x[0]) | (X >= m.x[-1]) | (Y <= m.y[0]) | (Y >= m.y[-1])
        T4[act[arriba]] = (T_cielo + 273.15) ** 4
        T4[act[lado & ~arriba]] = (T_amb + 273.15) ** 4
        fuera = arriba | lado
        i = np.clip(np.searchsorted(m.x, X) - 1, 0, m.nx - 1)
        j = np.clip(np.searchsorted(m.y, Y) - 1, 0, m.ny - 1)
        kk = np.clip(np.searchsorted(m.z, Z) - 1, 0, m.nz - 1)
        solido = ~fuera & (m.zid[kk, j, i] != aire)
        a, b, c = i[solido], j[solido], kk[solido]
        Ts = Tc[c, b, a].astype(float)
        if F is not None:            # temperatura de la cara cruzada (superficie)
            A = act[solido]
            pa, pb, pc = pi_[A], pj_[A], pk_[A]
            for d, cambio in ((2, c != pc), (0, a != pa), (1, b != pb)):
                if d == 2:
                    v = F[2][np.maximum(c, pc), b, a]
                elif d == 0:
                    v = F[0][c, b, np.maximum(a, pa)]
                else:
                    v = F[1][c, np.maximum(b, pb), a]
                usar = cambio & ~np.isnan(v)
                Ts = np.where(usar, v, Ts)
                cambio_tomado = usar
                pc = np.where(cambio_tomado, c, pc); pa = np.where(cambio_tomado, a, pa); pb = np.where(cambio_tomado, b, pb)
        T4[act[solido]] = (Ts + 273.15) ** 4
        if eps is not None:
            W[act[solido]] = eps[m.zid[c, b, a]]
        sigue = ~(fuera | solido)
        act = act[sigue]
        pi_[act] = i[sigue]; pj_[act] = j[sigue]; pk_[act] = kk[sigue]
        # paso: fino cerca del edificio, grueso lejos
        h = np.minimum(np.diff(m.x)[i[sigue]], np.minimum(np.diff(m.y)[j[sigue]], np.diff(m.z)[kk[sigue]]))
        s[act] += np.clip(0.4 * h, 0.03, 0.6)
    T4 = T4.reshape(P, n_rayos); W = W.reshape(P, n_rayos)
    trm = ((W * T4).sum(1) / W.sum(1)) ** 0.25 - 273.15
    out = np.full(I.shape, np.nan)
    out[ok] = trm
    return out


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

    t_dia = [t_ini + h * 3600.0 for h in range(25)]
    _postprocesar(caso, [t for t in t_dia if os.path.isdir(os.path.join(caso, f"{t:g}"))])
    d0 = os.path.join(caso, f"{t_ini:g}", "aire")
    frames, trm = [], []
    aire = m.zonas.index("aire")
    z_p = cfg["interior"][0][0][2] + 1.1              # 1,1 m sobre el piso interior
    tc_s, Tc_v = _tabla_borde(caso, "CIELO")
    ta_s, Ta_v = _tabla_borde(caso, "LATERALES")
    for t in tiempos:
        full = np.zeros(nx * ny * nz, dtype=np.float32)
        tn = f"{t:g}"
        for r in regiones:
            v = leer_lista(os.path.join(caso, tn, r, "T"), "<f8")
            full[addr[r]] = v
        Tfull = full.reshape(nz, ny, nx) - 273.15
        T = Tfull[sl]
        eps_z = np.array([1.0 if z == "aire" else REVESTIMIENTOS[cfg["regiones"][z]["revest"]]["eps"]
                          for z in m.zonas])
        Fc = temperaturas_cara(caso, t, m, [r for r in regiones if r != "aire"], d0)
        tr = t_radiante(Tfull, m, aire, z_p, ix, iy,
                        np.interp(t, tc_s, Tc_v) - 273.15, np.interp(t, ta_s, Ta_v) - 273.15, Fc, eps_z)
        trm.append(np.where(np.isnan(tr), 0, np.clip(np.round((tr - T0) / DT), 1, 255)).astype(np.uint8))
        print(f"     T radiante a z={z_p:.2f} m: {np.nanmin(tr):.1f} .. {np.nanmax(tr):.1f} C")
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
    fl = flujos(caso, cfg, t_ini)
    for k, v in fl["series"].items():
        print(f"  flujo {k:18s} max {max(v):8.1f} kW   {np.trapz(v, fl['horas']):8.1f} kWh/dia")
    meta = dict(
        flujos=fl, trm=dict(z=z_p),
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
        fh.write(f'  T: "{base64.b64encode(np.stack(frames).tobytes()).decode()}",\n')
        fh.write(f'  Trm: "{base64.b64encode(np.stack(trm).tobytes()).decode()}"\n}};\n')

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
