#!/usr/bin/env python3
"""
CASO 2 - Nave industrial (Santa Fe), 40 x 20 m, altura 7 m.

Vista en planta (x = Este, y = Norte):

   y=20 +==================================================+
        |        :L:            :L:            :L:        |   L = lucernarios
        |        :L:   [M]      :L:   [M]  [M] :L:        |       policarbonato
      [PORTON]   :L:            :L:            :L:    [PORTON]
        +--------+:L:            :L:            :L:        |   M = maquinas
        |OFICINA |                                         |       (10 kW c/u,
        |        P                                         |        7 a 17 hs)
   y=0  +==[V]===+=========================================+
       x=0                                               x=40

Envolvente:  zocalo de bloques de H° (h = 1.5 m) + cerramiento y cubierta
segun la variante; cada elemento en 2 capas de malla (ext / int) con su
inercia. Oficina interior con tabiques y losa de H°A°. Platea de H°A° sobre
terreno.

Uso:  python3 casos/nave_industrial.py [variante]
      variantes: chapa_sola | chapa_aislada | panel_PUR_blanco
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from simtermica.caso import Caso  # noqa: E402

VARIANTES = {
    #                     sistema cerramiento/cubierta  revest. exterior           revest. interior
    "chapa_sola":       ("chapa_sola",            "chapa_galvanizada",       "chapa_galvanizada"),
    "chapa_aislada":    ("chapa_lana_vidrio_50",  "chapa_galvanizada",       "foil_aluminio"),
    "panel_PUR_blanco": ("panel_sandwich_PUR_50", "chapa_prepintada_blanca", "chapa_prepintada_blanca"),
}

LX, LY, H, E, EC = 40.0, 20.0, 7.0, 0.2, 0.2
ZP, HZ = 0.15, 1.5           # platea, altura de zocalo


def geometria():
    c = []
    for zona, z0, z1 in (("zocalo", 0.0, HZ), ("cerram", HZ, H)):
        c.append((zona + "E", (0, 0, z0), (LX, LY, z1)))
        c.append((zona + "I", (0.1, 0.1, z0), (LX - 0.1, LY - 0.1, z1)))
    c.append(("aire", (E, E, 0.0), (LX - E, LY - E, H)))
    c.append(("platea", (E, E, 0.0), (LX - E, LY - E, ZP)))
    # cubierta en 2 capas + lucernarios
    c.append(("cubiertaI", (0, 0, H), (LX, LY, H + 0.1)))
    c.append(("cubiertaE", (0, 0, H + 0.1), (LX, LY, H + EC)))
    for x0 in (8.5, 19.25, 29.5):
        c.append(("lucernarios", (x0, 2.0, H), (x0 + 1.5, LY - 2.0, H + EC)))
    # portones de chapa (Este y Oeste)
    c.append(("portones", (0, 7.5, ZP), (E, 12.5, 5.15)))
    c.append(("portones", (LX - E, 7.5, ZP), (LX, 12.5, 5.15)))
    # oficina en el angulo SO
    xo, yo, ho = 8.2, 6.2, 3.15
    c += [("tabiques", (xo - 0.15, E, ZP), (xo, yo, ho)),
          ("tabiques", (E, yo - 0.15, ZP), (xo, yo, ho)),
          ("losaOficina", (E, E, ho), (xo, yo, ho + 0.2)),
          ("aire", (xo - 0.15, 2.0, ZP), (xo, 3.0, 2.25)),               # puerta
          ("vidrios", (3.0, yo - 0.15, 1.05), (5.0, yo, 2.25)),          # visor a la nave
          ("aire", (2.0, 0.0, 1.05), (6.0, E, 2.25)),                    # ventana exterior
          ("vidrios", (2.0, 0.1, 1.05), (6.0, E, 2.25))]
    # maquinas
    for x0 in (14.0, 22.0, 30.0):
        c.append(("maquinas", (x0, 13.0, ZP), (x0 + 2.0, 14.5, ZP + 1.5)))
    return c


def horario_maquinas(potencia_total, dias):
    """Tabla (t, W): encendidas de 7 a 17 hs."""
    t = []
    for d in range(dias):
        b = d * 86400
        t += [(b + 7 * 3600 - 1, 0.0), (b + 7 * 3600, potencia_total),
              (b + 17 * 3600, potencia_total), (b + 17 * 3600 + 1, 0.0)]
    return [(0, 0.0)] + t + [(dias * 86400, 0.0)]


def config(variante="chapa_sola"):
    sis, rext, rint = VARIANTES[variante]
    dias = 3
    reg = {
        "zocaloE":   dict(sistema="zocalo_bloque_hormigon", espesor=E, n=2, capa=0, lado="ext", revest="hormigon_gris"),
        "zocaloI":   dict(sistema="zocalo_bloque_hormigon", espesor=E, n=2, capa=1, lado="int", revest="hormigon_gris"),
        "cerramE":   dict(sistema=sis, espesor=E, n=2, capa=0, lado="ext", revest=rext),
        "cerramI":   dict(sistema=sis, espesor=E, n=2, capa=1, lado="int", revest=rint),
        "cubiertaE": dict(sistema=sis, espesor=EC, n=2, capa=0, lado="ext", revest=rext),
        "cubiertaI": dict(sistema=sis, espesor=EC, n=2, capa=1, lado="int", revest=rint),
        "lucernarios": dict(sistema="policarbonato_10", espesor=EC, lado="ambos", revest="policarbonato",
                            transparente=True),
        "portones":  dict(sistema="chapa_sola", espesor=E, lado="ambos", revest="chapa_galvanizada"),
        "platea":    dict(sistema="platea_industrial", espesor=ZP, lado="int", revest="hormigon_gris"),
        "tabiques":  dict(sistema="tabique_hueco_12", espesor=0.15, lado="int", revest="interior_yeso_claro"),
        "losaOficina": dict(sistema="hormigon_armado_20", espesor=0.2, lado="int", revest="interior_yeso_claro"),
        "vidrios":   dict(sistema="vidrio_simple_4", espesor=0.1, lado="ambos", revest="vidrio", transparente=True),
        "maquinas":  dict(sistema="maquina_acero", espesor=1.0, lado="int", revest="acero_pintado",
                          fuente_W=horario_maquinas(30000.0, dias)),
        "terreno":   dict(sistema="terreno", espesor=1.0, lado="ext", revest="suelo_pasto"),
    }
    return dict(
        directorio=os.path.join(os.path.dirname(__file__), "..", "Casos",
                                f"NaveIndustrial_{variante}"),
        dominio=((-10.0, LX + 10.0), (-10.0, LY + 10.0), (-2.0, 15.0)),
        bbox=((0.0, LX), (0.0, LY), (0.0, H + EC)),
        h_in=0.5, h_out=2.0,
        cajas=geometria(),
        regiones=reg,
        interior=[((0.1, 0.1, ZP), (LX - 0.1, LY - 0.1, H))],
        renovaciones_h=2.0,
        clima=dict(Tmax=33.0, Tmin=21.0, dias=dias),
        sol=dict(dia=21),
        T_suelo=292.0,
        deltaT=(200 if variante == "panel_PUR_blanco" else 600),   # capas livianas: paso menor (acople explicito)
        writeInterval=3600, agglom=400,
        sondas={
            "aire": [(20.0, 6.0, 1.5, "nave h=1.5 m"), (20.0, 6.0, 6.0, "nave h=6 m"),
                     (4.0, 3.0, 1.5, "oficina"), (23.0, 15.5, 1.5, "junto a maquina"),
                     (-5.0, -5.0, 1.5, "exterior")],
            "cubiertaE": [(14.0, 10.0, H + 0.15, "cubierta capa ext")],
            "cubiertaI": [(14.0, 10.0, H + 0.05, "cubierta capa int")],
            "cerramE":   [(20.0, 0.05, 4.0, "cerramiento S ext"), (0.05, 16.0, 4.0, "cerramiento O ext")],
            "cerramI":   [(20.0, 0.15, 4.0, "cerramiento S int"), (0.15, 16.0, 4.0, "cerramiento O int")],
            "maquinas":  [(23.0, 13.75, 0.9, "maquina central")],
            "platea":    [(20.0, 6.0, 0.075, "platea")],
        },
    )


if __name__ == "__main__":
    v = sys.argv[1] if len(sys.argv) > 1 else "chapa_sola"
    caso = Caso(config(v)).generar()
    print("Caso escrito en", os.path.abspath(caso.dir))
