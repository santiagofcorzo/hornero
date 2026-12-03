#!/usr/bin/env python3
"""
CASO 1 - Vivienda litoral (Santa Fe) con inercia termica de muros y losa.

Planta imaginada (x = Este, y = Norte), 12.0 x 9.0 m + galeria al Norte:

   y=11.5 +--o---------------o---------------o--+   galeria (losa H°A°
          |              GALERIA                |    sobre columnas)
   y=9.0  +==[PV]====[V]==============[V]=======+
          |                       |             |
          [V]   ESTAR-COMEDOR      P   COCINA   |
          |                       |             |
   y=4.35 +-----P----------P-----------P--------+  tabique
          |  DORM 1  | BANIO |      DORM 2     [V]
          |          |       |                  |
   y=0    +===[V]========[v]=========[V]========+
         x=0                                   x=12

Muros exteriores de 0.30 m resueltos en 3 capas (muroE / muroM / muroI),
losa de 0.20 m en 2 capas (losaE / losaI), piso, tabiques, vidrios y
terreno: cada uno es una region solida con su masa termica.

Uso:  python3 casos/vivienda_litoral.py [variante]
      variantes: base | oscuro | aislado | liviano
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from simtermica.caso import Caso  # noqa: E402

VARIANTES = {
    # muro                      revestimiento ext   techo              revest. techo
    "base":    ("muro_ladrillo_macizo_30", "revoque_blanco", "losa_tradicional", "membrana_aluminizada"),
    "oscuro":  ("muro_ladrillo_macizo_30", "pintura_oscura", "losa_tradicional", "membrana_negra"),
    "aislado": ("muro_hueco_18_EIFS",      "revoque_blanco", "losa_aislada",     "membrana_blanca_reflect"),
    "liviano": ("muro_steel_frame",        "pintura_clara",  "losa_tradicional", "membrana_aluminizada"),
}

LX, LY, H, EM, EL = 12.0, 9.0, 2.95, 0.30, 0.20   # planta, altura, espesores
YG = 11.5                                           # fondo de galeria
ZP = 0.15                                           # nivel de piso terminado


def geometria():
    c = []
    # --- muros perimetrales en 3 capas (cajas concentricas)
    for n, zona in enumerate(("muroE", "muroM", "muroI")):
        d = 0.1 * n
        c.append((zona, (d, d, 0.0), (LX - d, LY - d, H)))
    c.append(("aire", (EM, EM, 0.0), (LX - EM, LY - EM, H)))
    c.append(("piso", (EM, EM, 0.0), (LX - EM, LY - EM, ZP)))

    # --- tabiques interiores (0.15 m) y puertas
    t = 0.15
    c += [("tabiques", (EM, 4.20, ZP), (LX - EM, 4.35, H)),
          ("tabiques", (4.00, EM, ZP), (4.15, 4.20, H)),
          ("tabiques", (6.00, EM, ZP), (6.15, 4.20, H)),
          ("tabiques", (7.50, 4.35, ZP), (7.65, LY - EM, H))]
    zpu = 2.25
    c += [("aire", (2.50, 4.20, ZP), (3.40, 4.35, zpu)),    # dorm 1
          ("aire", (4.60, 4.20, ZP), (5.50, 4.35, zpu)),    # banio
          ("aire", (8.00, 4.20, ZP), (8.90, 4.35, zpu)),    # dorm 2
          ("aire", (7.50, 6.00, ZP), (7.65, 6.90, zpu))]    # cocina

    # --- aberturas: vano en el muro + vidrio en la capa media
    def ventana(lado, a0, a1, z0, z1):
        if lado == "N":
            c.append(("aire", (a0, LY - EM, z0), (a1, LY, z1)))
            c.append(("vidrios", (a0, LY - 0.2, z0), (a1, LY - 0.1, z1)))
        elif lado == "S":
            c.append(("aire", (a0, 0, z0), (a1, EM, z1)))
            c.append(("vidrios", (a0, 0.1, z0), (a1, 0.2, z1)))
        elif lado == "E":
            c.append(("aire", (LX - EM, a0, z0), (LX, a1, z1)))
            c.append(("vidrios", (LX - 0.2, a0, z0), (LX - 0.1, a1, z1)))
        elif lado == "O":
            c.append(("aire", (0, a0, z0), (EM, a1, z1)))
            c.append(("vidrios", (0.1, a0, z0), (0.2, a1, z1)))

    ventana("N", 1.50, 3.50, ZP, 2.25)     # puerta-ventana estar
    ventana("N", 4.50, 6.00, 1.05, 2.25)   # ventana estar
    ventana("N", 9.00, 10.50, 1.05, 2.25)  # cocina
    ventana("S", 1.50, 3.00, 1.05, 2.25)   # dorm 1
    ventana("S", 4.60, 5.40, 1.65, 2.25)   # banio
    ventana("S", 8.00, 9.50, 1.05, 2.25)   # dorm 2
    ventana("E", 1.50, 3.00, 1.05, 2.25)   # dorm 2
    ventana("O", 6.00, 7.50, 1.05, 2.25)   # estar

    # --- losa en 2 capas + galeria
    c.append(("losaI", (0, 0, H), (LX, LY, H + 0.1)))
    c.append(("losaE", (0, 0, H + 0.1), (LX, LY, H + EL)))
    c.append(("alero", (0, LY, H), (LX, YG, H + EL)))
    for x0 in (0.0, 5.85, LX - 0.3):
        c.append(("columnas", (x0, YG - 0.3, 0.0), (x0 + 0.3, YG, H)))
    return c


def config(variante="base"):
    muro, rev_muro, techo, rev_techo = VARIANTES[variante]
    reg = {
        "muroE":    dict(sistema=muro, espesor=EM, n=3, capa=0, lado="ext", revest=rev_muro),
        "muroM":    dict(sistema=muro, espesor=EM, n=3, capa=1, lado="ext", revest=rev_muro),
        "muroI":    dict(sistema=muro, espesor=EM, n=3, capa=2, lado="int", revest="interior_yeso_claro"),
        "losaE":    dict(sistema=techo, espesor=EL, n=2, capa=0, lado="ext", revest=rev_techo),
        "losaI":    dict(sistema=techo, espesor=EL, n=2, capa=1, lado="int", revest="interior_yeso_claro"),
        "alero":    dict(sistema="hormigon_armado_20", espesor=EL, lado="ext", revest="hormigon_gris"),
        "columnas": dict(sistema="hormigon_armado_20", espesor=0.2, lado="ext", revest="revoque_blanco"),
        "tabiques": dict(sistema="tabique_hueco_12", espesor=0.15, lado="int", revest="interior_yeso_claro"),
        "piso":     dict(sistema="piso_vivienda", espesor=ZP, lado="int", revest="piso_ceramico"),
        "vidrios":  dict(sistema="vidrio_simple_4", espesor=0.1, lado="ambos", revest="vidrio",
                         transparente=True),
        "terreno":  dict(sistema="terreno", espesor=1.0, lado="ext", revest="suelo_pasto"),
    }
    zs = 1.5
    return dict(
        directorio=os.path.join(os.path.dirname(__file__), "..", "Casos",
                                f"VivendaLitoral_Inercia_{variante}"),
        dominio=((-8.0, LX + 8.0), (-8.0, YG + 8.0), (-2.0, 9.0)),
        bbox=((0.0, LX), (0.0, YG), (0.0, H + EL)),
        h_in=0.25, h_out=1.5,
        cajas=geometria(),
        regiones=reg,
        interior=[((0.15, 0.15, ZP), (LX - 0.15, LY - 0.15, H))],
        renovaciones_h=1.0,
        clima=dict(Tmax=33.0, Tmin=21.0, dias=3),      # verano (enero)
        sol=dict(dia=21),                              # 21 de enero
        T_suelo=292.0,
        deltaT=(200 if variante == "liviano" else 600),   # capas livianas: paso menor (acople explicito)
        writeInterval=3600, agglom=400,
        sondas={
            "aire": [(2.15, 2.25, zs, "dormitorio 1"), (5.07, 2.25, zs, "banio"),
                     (9.0, 2.25, zs, "dormitorio 2"), (3.9, 6.5, zs, "estar-comedor"),
                     (9.6, 6.5, zs, "cocina"), (-4.0, -4.0, zs, "exterior")],
            # muro Oeste del estar (sol de la tarde): capas ext / media / int
            "muroE": [(0.05, 5.0, zs, "muro O - capa ext"), (6.0, 8.95, zs, "muro N - capa ext")],
            "muroM": [(0.15, 5.0, zs, "muro O - capa media")],
            "muroI": [(0.25, 5.0, zs, "muro O - capa int"), (6.0, 8.75, zs, "muro N - capa int")],
            "losaE": [(6.0, 4.5, H + 0.15, "losa - capa sup")],
            "losaI": [(6.0, 4.5, H + 0.05, "losa - capa inf")],
        },
    )


if __name__ == "__main__":
    v = sys.argv[1] if len(sys.argv) > 1 else "base"
    caso = Caso(config(v)).generar()
    print("Caso escrito en", os.path.abspath(caso.dir))
