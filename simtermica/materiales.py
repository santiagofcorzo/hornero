"""
Biblioteca de materiales, sistemas constructivos y revestimientos.

Valores de referencia tomados de IRAM 11601 (propiedades termofisicas de
materiales de construccion) y bibliografia usual; deben ajustarse con
ensayos / fichas tecnicas en el marco del proyecto.

Unidades: rho [kg/m3], cp [J/kg/K], k [W/m/K], espesores [m].
"""

import math

# ---------------------------------------------------------------------------
# Materiales homogeneos
# ---------------------------------------------------------------------------
MATERIALES = {
    #  nombre                     rho     cp      k
    "revoque_cal_cemento":     (1900.0,  840.0, 0.93),
    "enlucido_yeso":           (1000.0,  840.0, 0.40),
    "ladrillo_macizo":         (1600.0,  840.0, 0.81),
    "ladrillo_hueco_18":       ( 800.0,  840.0, 0.42),   # equivalente (con camaras)
    "bloque_hormigon_20":      (1200.0,  880.0, 1.00),   # equivalente (con camaras)
    "hormigon_armado":         (2400.0, 1000.0, 1.63),
    "hormigon_pobre":          (1600.0, 1000.0, 0.76),   # contrapiso
    "carpeta_cemento":         (2000.0,  840.0, 1.13),
    "ceramico_piso":           (2000.0,  840.0, 1.05),
    "membrana_asfaltica":      (1100.0, 1000.0, 0.17),
    "eps_20":                  (  20.0, 1450.0, 0.035),  # poliestireno expandido
    "lana_vidrio":             (  14.0,  840.0, 0.040),
    "poliuretano_40":          (  40.0, 1400.0, 0.025),
    "placa_yeso":              ( 800.0, 1000.0, 0.25),   # durlock
    "osb":                     ( 650.0, 1700.0, 0.13),
    "placa_cementicia":        (1200.0,  840.0, 0.35),
    "acero":                   (7850.0,  460.0, 50.0),
    "vidrio":                  (2500.0,  840.0, 1.00),
    "policarbonato_alveolar":  ( 170.0, 1200.0, 0.06),   # equivalente 10 mm
    "suelo_humedo":            (1800.0, 1200.0, 1.20),   # suelo arcilloso del litoral
}

# ---------------------------------------------------------------------------
# Sistemas constructivos: lista de capas (material, espesor) de AFUERA hacia
# ADENTRO. Su espesor real NO tiene por que coincidir con el espesor del
# elemento en la malla: se homogeneiza conservando resistencia termica y
# capacidad calorifica por unidad de area (ver homogeneizar()).
# ---------------------------------------------------------------------------
SISTEMAS = {
    # --- muros de vivienda --------------------------------------------------
    "muro_ladrillo_macizo_30": [
        ("revoque_cal_cemento", 0.020),
        ("ladrillo_macizo", 0.260),
        ("revoque_cal_cemento", 0.020),
    ],
    "muro_hueco_18_EIFS": [            # ladrillo hueco + aislacion exterior
        ("revoque_cal_cemento", 0.005),  # base coat armada
        ("eps_20", 0.050),
        ("ladrillo_hueco_18", 0.180),
        ("revoque_cal_cemento", 0.020),
    ],
    "muro_steel_frame": [              # construccion en seco (baja inercia)
        ("placa_cementicia", 0.010),
        ("osb", 0.012),
        ("lana_vidrio", 0.100),
        ("placa_yeso", 0.0125),
    ],
    "tabique_hueco_12": [
        ("enlucido_yeso", 0.015),
        ("ladrillo_hueco_18", 0.120),
        ("enlucido_yeso", 0.015),
    ],
    "tabique_durlock": [
        ("placa_yeso", 0.0125),
        ("lana_vidrio", 0.070),
        ("placa_yeso", 0.0125),
    ],
    # --- techos -------------------------------------------------------------
    "losa_tradicional": [
        ("membrana_asfaltica", 0.004),
        ("carpeta_cemento", 0.020),
        ("hormigon_pobre", 0.080),
        ("hormigon_armado", 0.120),
        ("enlucido_yeso", 0.015),
    ],
    "losa_aislada": [
        ("membrana_asfaltica", 0.004),
        ("carpeta_cemento", 0.020),
        ("eps_20", 0.050),
        ("hormigon_pobre", 0.060),
        ("hormigon_armado", 0.120),
        ("enlucido_yeso", 0.015),
    ],
    "techo_liviano_chapa": [           # chapa + aislacion + cielorraso
        ("acero", 0.0005),
        ("lana_vidrio", 0.050),
        ("placa_yeso", 0.0125),
    ],
    # --- pisos / terreno ----------------------------------------------------
    "piso_vivienda": [
        ("ceramico_piso", 0.010),
        ("carpeta_cemento", 0.030),
        ("hormigon_pobre", 0.110),
    ],
    "platea_industrial": [
        ("hormigon_armado", 0.150),
    ],
    "terreno": [("suelo_humedo", 1.0)],
    # --- vidrios ------------------------------------------------------------
    "vidrio_simple_4": [("vidrio", 0.004)],
    "dvh_4_9_4": [("vidrio", 0.004), ("lana_vidrio", 0.0035), ("vidrio", 0.004)],
    # (camara de aire de DVH aproximada como resistencia equivalente)
    # --- nave industrial ----------------------------------------------------
    "chapa_sola": [("acero", 0.0005)],
    "chapa_lana_vidrio_50": [("acero", 0.0005), ("lana_vidrio", 0.050)],
    "panel_sandwich_PUR_50": [
        ("acero", 0.0005), ("poliuretano_40", 0.050), ("acero", 0.0005)],
    "zocalo_bloque_hormigon": [
        ("bloque_hormigon_20", 0.190), ("revoque_cal_cemento", 0.010)],
    "policarbonato_10": [("policarbonato_alveolar", 0.010)],
    "hormigon_armado_20": [("hormigon_armado", 0.200)],
    "maquina_acero": [("acero", 1.0)],
}

# ---------------------------------------------------------------------------
# Revestimientos / terminaciones superficiales: propiedades opticas.
#   alfa : absortancia solar  (banda corta)
#   eps  : emisividad infrarroja (banda larga)
# ---------------------------------------------------------------------------
REVESTIMIENTOS = {
    "revoque_blanco":            dict(alfa=0.30, eps=0.90),
    "pintura_clara":             dict(alfa=0.40, eps=0.90),
    "ladrillo_visto":            dict(alfa=0.70, eps=0.90),
    "pintura_oscura":            dict(alfa=0.85, eps=0.90),
    "membrana_aluminizada":      dict(alfa=0.40, eps=0.50),
    "membrana_blanca_reflect":   dict(alfa=0.20, eps=0.90),   # "cool roof"
    "membrana_negra":            dict(alfa=0.90, eps=0.90),
    "chapa_galvanizada":         dict(alfa=0.65, eps=0.25),
    "chapa_prepintada_blanca":   dict(alfa=0.30, eps=0.85),
    "foil_aluminio":             dict(alfa=0.15, eps=0.05),
    "interior_yeso_claro":       dict(alfa=0.40, eps=0.90),
    "piso_ceramico":             dict(alfa=0.60, eps=0.90),
    "hormigon_gris":             dict(alfa=0.65, eps=0.90),
    "vidrio":                    dict(alfa=0.05, eps=0.84),   # transparente al sol
    "policarbonato":             dict(alfa=0.10, eps=0.90),   # transparente al sol
    "suelo_pasto":               dict(alfa=0.75, eps=0.95),
    "acero_pintado":             dict(alfa=0.70, eps=0.90),
}


def homogeneizar(sistema, espesor_malla, n_celdas):
    """
    Reparte un sistema constructivo multicapa en `n_celdas` capas de malla de
    igual espesor (espesor_malla / n_celdas) y devuelve, para cada capa de
    malla, propiedades equivalentes (rho, cp, k) que conservan:
      - la resistencia termica R [m2K/W] del tramo de sistema que representa
      - la capacidad calorifica por unidad de area C [J/m2K]
    Asi la malla no necesita resolver capas de pocos milimetros
    (chapa, pintura, EPS) y el sistema constructivo es un dato de entrada.
    """
    capas = SISTEMAS[sistema] if isinstance(sistema, str) else sistema
    D = sum(e for _, e in capas)
    dslice = D / n_celdas
    t = espesor_malla / n_celdas
    out = []
    # recorrer el sistema en tramos de igual espesor real
    limites = [i * dslice for i in range(n_celdas + 1)]
    for s in range(n_celdas):
        a, b = limites[s], limites[s + 1]
        R = 0.0
        C = 0.0
        M = 0.0
        z = 0.0
        for mat, e in capas:
            lo, hi = max(a, z), min(b, z + e)
            if hi > lo:
                rho, cp, k = MATERIALES[mat]
                d = hi - lo
                R += d / k
                C += d * rho * cp
                M += d * rho
            z += e
        # tope de conductividad: capas metalicas delgadas dan k_eq ~1e4, lo que
        # deja la matriz mal condicionada (el solver no itera). Con 100 W/mK la
        # resistencia de la capa sigue siendo despreciable (< 1e-3 m2K/W).
        k_eq = min(t / R, 100.0)
        rho_eq = M / t
        cp_eq = C / M
        out.append(dict(rho=rho_eq, cp=cp_eq, k=k_eq, R=R, C=C))
    return out


def resumen_sistema(sistema):
    capas = SISTEMAS[sistema]
    R = sum(e / MATERIALES[m][2] for m, e in capas)
    C = sum(e * MATERIALES[m][0] * MATERIALES[m][1] for m, e in capas)
    U = 1.0 / (R + 0.13 + 0.04)
    return dict(R=R, C_kJ=C / 1e3, U=U,
                espesor=sum(e for _, e in capas))


if __name__ == "__main__":
    for s in SISTEMAS:
        r = resumen_sistema(s)
        print(f"{s:28s} e={r['espesor']:.3f} m  R={r['R']:.3f} m2K/W  "
              f"U={r['U']:.2f} W/m2K  C={r['C_kJ']:.0f} kJ/m2K")
