#!/usr/bin/env python3
"""
Figuras de resultados (ultimo dia simulado = regimen periodico).

Uso:  python3 casos/graficar.py vivienda base
      python3 casos/graficar.py nave chapa_sola
"""
import glob
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

sys.path.insert(0, os.path.dirname(__file__))
import nave_industrial  # noqa: E402
import vivienda_litoral  # noqa: E402

SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17",
          "#6a4ce2", "#ec4647"]
TXT, TXT2 = "#191919", "#666666"


def leer_sonda(caso, region):
    f = glob.glob(os.path.join(caso, "postProcessing", f"sondas_{region}", "*", "*", "T"))
    if not f:
        return None, None
    d = np.loadtxt(sorted(f)[-1], comments="#")
    return d[:, 0], d[:, 1:] - 273.15


def estilo(ax, titulo):
    ax.set_title(titulo, loc="left", fontsize=11, color=TXT, fontweight="bold")
    ax.set_xlabel("hora oficial GMT-3 (tercer dia simulado)", color=TXT2, fontsize=9)
    ax.set_ylabel("temperatura [°C]", color=TXT2, fontsize=9)
    ax.set_xlim(0, 24)
    ax.set_xticks(range(0, 25, 3))
    ax.grid(color="#e6e6e6", lw=0.8)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color("#bbbbbb")
    ax.tick_params(colors=TXT2, labelsize=8)
    ax.legend(frameon=False, fontsize=8, labelcolor=TXT, loc="upper left")


def panel(ax, caso, grupos, titulo, t_ext):
    i = 0
    t0 = None
    for region, idx_labels in grupos:
        t, T = leer_sonda(caso, region)
        if t is None:
            continue
        t0 = t[-1] - 86400 if t0 is None else t0
        m = t >= t0
        h = (t[m] - t0) / 3600
        for j, lab in idx_labels:
            ax.plot(h, T[m, j], lw=2, color=SERIES[i % 8], label=lab)
            k = np.argmax(T[m, j])
            ax.plot(h[k], T[m, j][k], "o", ms=5, color=SERIES[i % 8],
                    mec="white", mew=1.5)
            i += 1
    if t_ext is not None:
        t, T, j = t_ext
        m = t >= t0
        ax.plot((t[m] - t0) / 3600, T[m, j], lw=1.5, ls="--", color="#8c8c8c",
                label="aire exterior")
    estilo(ax, titulo)


def main():
    tipo, var = sys.argv[1], sys.argv[2]
    raiz = os.path.join(os.path.dirname(__file__), "..", "Casos")
    if tipo == "vivienda":
        caso = os.path.join(raiz, f"VivendaLitoral_Inercia_{var}")
        cfg = vivienda_litoral.config(var)
        ta, Ta = leer_sonda(caso, "aire")
        fig, axs = plt.subplots(1, 2, figsize=(13, 4.6), constrained_layout=True)
        panel(axs[0], caso, [("aire", [(0, "dormitorio 1 (S)"), (2, "dormitorio 2 (SE)"),
                                       (3, "estar-comedor (N)"), (4, "cocina (N)")])],
              "Aire interior por ambiente", (ta, Ta, 5))
        panel(axs[1], caso, [("losaE", [(0, "losa - capa superior")]),
                             ("losaI", [(0, "losa - capa inferior")]),
                             ("muroE", [(0, "muro O - capa exterior")]),
                             ("muroM", [(0, "muro O - capa media")]),
                             ("muroI", [(0, "muro O - capa interior")])],
              "Inercia: temperatura dentro de losa y muro Oeste", (ta, Ta, 5))
    else:
        caso = os.path.join(raiz, f"NaveIndustrial_{var}")
        cfg = nave_industrial.config(var)
        ta, Ta = leer_sonda(caso, "aire")
        fig, axs = plt.subplots(1, 2, figsize=(13, 4.6), constrained_layout=True)
        panel(axs[0], caso, [("aire", [(0, "nave h = 1.5 m"), (2, "oficina"),
                                       (3, "junto a maquinas")])],
              "Aire interior", (ta, Ta, 4))
        panel(axs[1], caso, [("cubiertaE", [(0, "cubierta - capa ext")]),
                             ("cubiertaI", [(0, "cubierta - capa int")]),
                             ("cerramE", [(1, "cerramiento O - ext")]),
                             ("maquinas", [(0, "maquina (10 kW, 7-17 h)")]),
                             ("platea", [(0, "platea de H°A°")])],
              "Envolvente, maquinas y platea", (ta, Ta, 4))
    fig.suptitle(f"{os.path.basename(caso)}  -  Santa Fe, {cfg['clima']['Tmax']:.0f}/"
                 f"{cfg['clima']['Tmin']:.0f} °C, dia {cfg['sol']['dia']}",
                 x=0.01, ha="left", fontsize=12, color=TXT)
    out = os.path.join(caso, f"resultados_{var}.png")
    fig.savefig(out, dpi=150)
    print("figura:", os.path.abspath(out))


if __name__ == "__main__":
    main()
