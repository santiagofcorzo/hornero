"""
Generador de casos OpenFOAM (v2406, chtMultiRegionFoam) para simulacion
termica de edificios con:
  - radiacion solar directa/difusa con seguimiento solar (solarLoad)
  - intercambio infrarrojo entre superficies y con el cielo (viewFactor)
  - conduccion transitoria en muros, losas, pisos y terreno (regiones solidas
    con inercia termica)
  - aire interior bien mezclado + infiltracion, aire exterior impuesto por
    el clima (modo "rapido", apto para simular varios dias)
"""
import os
import shutil
import numpy as np

from .materiales import homogeneizar, REVESTIMIENTOS
from .malla import Malla

CP_AIRE = 1005.0
RHO_AIRE = 1.2
MU_AIRE = 1.8e-5
PR = 0.7
DELTA_PIEL = 0.1          # espesor de la celda de aire junto a superficies
H_CONV = dict(ext=12.0, int=3.0, ambos=7.0)   # W/m2K convectivo
KAPPA_MEZCLA = 20.0       # conductividad efectiva del aire (mezcla) W/m/K

# Perfil horario ASHRAE: fraccion del rango diario por debajo de la maxima
ASHRAE = [0.87, 0.92, 0.96, 0.99, 1.00, 0.98, 0.93, 0.84, 0.71, 0.56, 0.39,
          0.23, 0.11, 0.03, 0.00, 0.03, 0.10, 0.21, 0.34, 0.47, 0.58, 0.68,
          0.76, 0.82]

HEADER = """/*--------------------------------*- C++ -*----------------------------------*\\
| Generado por simtermica - Proyecto IO 2026 (Santa Fe)                       |
| OpenFOAM v2406                                                              |
\\*---------------------------------------------------------------------------*/
FoamFile
{{
    version     2.0;
    format      ascii;
    class       {cls};
    location    "{loc}";
    object      {obj};
}}
// * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * //

"""


def _w(caso, rel, body, cls="dictionary"):
    path = os.path.join(caso, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    loc, obj = os.path.split(rel)
    with open(path, "w") as fh:
        fh.write(HEADER.format(cls=cls, loc=loc, obj=obj) + body
                 + "\n// ************************************************************************* //\n")


def perfil_clima(Tmax, Tmin, dias):
    """Tabla (t[s], Tamb[K], Tcielo[K]) horaria para `dias` dias."""
    rows = []
    for h in range(24 * dias + 1):
        f = ASHRAE[(h - 1) % 24]          # ASHRAE: hora 1..24
        Ta = Tmax - f * (Tmax - Tmin) + 273.15
        Tsky = 0.0552 * Ta ** 1.5            # Swinbank
        rows.append((h * 3600.0, Ta, Tsky))
    return rows


def _tabla(rows, col):
    return "table\n    (\n" + "\n".join(
        f"        ({r[0]:.0f} {r[col]:.3f})" for r in rows) + "\n    )"


class Caso:
    def __init__(self, cfg):
        self.cfg = cfg
        self.dir = cfg["directorio"]

    # ------------------------------------------------------------------
    def generar(self):
        cfg = self.cfg
        if os.path.exists(self.dir):
            shutil.rmtree(self.dir)
        os.makedirs(self.dir)
        m = Malla(cfg["dominio"], cfg["bbox"], cfg["cajas"],
                  h_in=cfg.get("h_in", 0.25), h_out=cfg.get("h_out", 1.5))
        self.m = m
        print(m.resumen())
        regiones = cfg["regiones"]
        for z in m.zonas:
            if z != "aire" and z not in regiones:
                raise ValueError(f"zona sin definir: {z}")
        self.solidos = [z for z in m.zonas if z != "aire"]
        self.ady = m.adyacencias()
        borde = m.zonas_en_borde()

        def lateral(z):
            return {"aire": "LATERALES", "terreno": "TERRENO_LATERAL"}[z]
        m.escribir(self.dir, lateral)

        self.clima = perfil_clima(cfg["clima"]["Tmax"], cfg["clima"]["Tmin"],
                                  cfg["clima"]["dias"])
        self.T0 = np.mean([r[1] for r in self.clima[:24]])
        self._sistema()
        self._aire()
        for s in self.solidos:
            self._solido(s)
        self._scripts()
        with open(os.path.join(self.dir, "malla_resumen.txt"), "w") as fh:
            fh.write(m.resumen())
            fh.write(self._tabla_regiones())
        return self

    def vecinos(self, z):
        return sorted(b for a, b in self.ady if a == z)

    # ------------------------------------------------------------------
    def _tabla_regiones(self):
        s = "\nRegion          sistema                     capa  rho_eq   cp_eq   k_eq    revestimiento\n"
        for z in self.solidos:
            r = self.cfg["regiones"][z]
            p = self._props(z)
            s += (f"{z:15s} {r['sistema']:27s} {str(r.get('capa','-')):4s} "
                  f"{p['rho']:7.1f} {p['cp']:7.1f} {p['k']:7.3f}  {r.get('revest','-')}\n")
        return s

    def _props(self, z):
        r = self.cfg["regiones"][z]
        n = r.get("n", 1)
        capas = homogeneizar(r["sistema"], r.get("espesor", 1.0), n)
        return capas[r.get("capa", 0)]

    # ------------------------------------------------------------------
    def _sistema(self):
        cfg = self.cfg
        dias = cfg["clima"]["dias"]
        dt = cfg.get("deltaT", 300)
        fluid = "aire"
        _w(self.dir, "constant/regionProperties",
           f"regions\n(\n    fluid ({fluid})\n    solid ({' '.join(self.solidos)})\n);\n")
        _w(self.dir, "constant/g",
           "dimensions [0 1 -2 0 0 0 0];\nvalue (0 0 -9.81);\n",
           cls="uniformDimensionedVectorField")

        # --- function objects: sondas y balances
        fo = ""
        sond = cfg.get("sondas", {})
        for region, pts in sond.items():
            fo += f"""
    sondas_{region}
    {{
        type            probes;
        libs            (sampling);
        region          {region};
        writeControl    timeStep;
        writeInterval   {max(1, int(900 // dt))};
        fields          (T);
        probeLocations
        (
{chr(10).join(f'            ({p[0]} {p[1]} {p[2]})   // {p[3]}' for p in pts)}
        );
    }}
"""
        for z in self.vecinos("aire"):
            fo += f"""
    sup_{z}
    {{
        type            surfaceFieldValue;
        libs            (fieldFunctionObjects);
        region          aire;
        writeControl    timeStep;
        writeInterval   {max(1, int(900 // dt))};
        writeFields     false;
        regionType      patch;
        name            aire_to_{z};
        operation       areaAverage;
        fields          (T qr);
    }}
"""
        _w(self.dir, "system/controlDict", f"""application     chtMultiRegionFoam;

startFrom       latestTime;
startTime       0;
stopAt          endTime;
endTime         {dias * 86400};   // {dias} dias (el ultimo es el periodico)
deltaT          {dt};
writeControl    adjustable;
writeInterval   {cfg.get('writeInterval', 3600)};
purgeWrite      0;
writeFormat     binary;
writePrecision  7;
writeCompression off;
timeFormat      general;
timePrecision   8;
runTimeModifiable true;
adjustTimeStep  no;
maxCo           1e6;
maxDi           1e6;

functions
{{{fo}}}
""")
        _w(self.dir, "system/fvSchemes", """ddtSchemes { default Euler; }
gradSchemes { default Gauss linear; }
divSchemes { default none; }
laplacianSchemes { default Gauss linear corrected; }
interpolationSchemes { default linear; }
snGradSchemes { default corrected; }
""")
        _w(self.dir, "system/fvSolution", """PIMPLE
{
    nOuterCorrectors 2;   // acople implicito entre regiones por paso
}
""")
        _w(self.dir, "system/decomposeParDict",
           f"numberOfSubdomains {cfg.get('nprocs', 8)};\nmethod scotch;\n")

    # ------------------------------------------------------------------
    def _rad_props(self, z):
        r = self.cfg["regiones"][z]
        rv = REVESTIMIENTOS[r["revest"]]
        transp = r.get("transparente", False)
        # viewFactor multiplica el flujo externo (sol absorbido por solarLoad)
        # por la emisividad IR: se escribe alfa/eps para que el sol absorbido
        # efectivo sea alfa*G (verificado en la cubierta de la nave).
        a_ef = round(rv['alfa'] / rv['eps'], 4)
        if transp:
            return f"""aire_to_{z}     // {r['revest']} (transparente a la radiacion solar)
{{
    type        transparent;
    wallAbsorptionEmissionModel
    {{
        type            multiBandAbsorption;
        absorptivity    ({a_ef});
        emissivity      ({rv['eps']});
    }}
}}
"""
        return f"""aire_to_{z}     // {r['revest']}
{{
    type        opaqueDiffusive;
    wallAbsorptionEmissionModel
    {{
        type            multiBandAbsorption;
        absorptivity    ({a_ef});     // alfa/eps (alfa solar = {rv['alfa']})
        emissivity      ({rv['eps']});     // emisividad infrarroja
    }}
}}
"""

    def _aire(self):
        cfg = self.cfg
        C = self.dir
        sol = cfg["sol"]
        vec = self.vecinos("aire")
        T0 = self.T0
        # kappa del aire en el seno = laminar + turbulenta "congelada".
        # laminar: valor fisico; turbulenta via alphat = rho nut / Prt.
        alpha_lam = MU_AIRE / PR
        alphat_bulk = KAPPA_MEZCLA / CP_AIRE
        nut = alphat_bulk * 0.85 / RHO_AIRE
        k0 = 0.1
        eps0 = 0.09 * k0 ** 2 / nut

        _w(C, "constant/aire/thermophysicalProperties", f"""thermoType
{{
    type            heRhoThermo;
    mixture         pureMixture;
    transport       const;
    thermo          hConst;
    equationOfState rhoConst;
    specie          specie;
    energy          sensibleEnthalpy;
}}

dpdt off;

mixture
{{
    specie          {{ molWeight 28.9; }}
    thermodynamics  {{ Cp {CP_AIRE}; Hf 0; }}
    equationOfState {{ rho {RHO_AIRE}; }}
    transport       {{ mu {MU_AIRE}; Pr {PR}; }}
}}
""")
        _w(C, "constant/aire/turbulenceProperties", """// Modo rapido: flujo congelado (frozenFlow). La viscosidad turbulenta
// fijada por k/epsilon iniciales representa la mezcla del aire en cada
// ambiente; en las paredes alphat fija el coeficiente convectivo h.
simulationType  RAS;
RAS
{
    RASModel        kEpsilon;
    turbulence      on;
    printCoeffs     off;
}
""")
        _w(C, "constant/aire/radiationProperties", f"""radiation       on;
radiationModel  viewFactor;

solarLoadCoeffs
{{
    sunDirectionModel           tracking;
    sunTrackingUpdateInterval   900;        // [s]
    localStandardMeridian       -3;         // GMT-3
    startDay                    {sol['dia']};        // dia del anio
    startTime                   0;          // 00:00 hs
    longitude                   -60.67;     // Santa Fe
    latitude                    -31.64;
    gridUp                      (0 0 1);
    gridEast                    (1 0 0);    // +x = Este, +y = Norte

    sunLoadModel    fairWeather;
    groundReflectivity 0.2;
    A       1163.2976;   // mismos coeficientes de las corridas previas
    B       0.2095;
    C       0.1268;

    spectralDistribution (1);
    solidCoupled    true;
    wallCoupled     false;
    useReflectedRays false;  // activar para reflexion especular/difusa (+ costo)

    absorptionEmissionModel none;
    scatterModel            none;
    sootModel               none;
}}

viewFactorCoeffs
{{
    smoothing           true;
    constantEmissivity  true;
    nBands              1;
    useSolarLoad        true;
}}

solverFreq 1;
absorptionEmissionModel none;
scatterModel    none;
sootModel       none;
""")
        brp = """// Revestimientos: absortancia solar (alfa) y emisividad IR (eps) por superficie
CIELO       // cielo: emite a T de cielo (Swinbank), no bloquea el sol
{
    type        transparent;
    wallAbsorptionEmissionModel
    { type multiBandAbsorption; absorptivity (0); emissivity (1); }
}
LATERALES   // horizonte a T ambiente
{
    type        transparent;
    wallAbsorptionEmissionModel
    { type multiBandAbsorption; absorptivity (0); emissivity (1); }
}

"""
        brp += "\n".join(self._rad_props(z) for z in vec)
        _w(C, "constant/aire/boundaryRadiationProperties", brp)
        _w(C, "constant/aire/viewFactorsDict", """writeViewFactorMatrix   false;
writePatchViewFactors   false;
writeFacesAgglomeration true;

patchAgglomeration
{
    viewFactorWall
    {
        nFacesInCoarsestLevel   %d;
        featureAngle            30;
    }
}

maxDynListLength 200000000;
""" % cfg.get("agglom", 60))

        # --- fvOptions: clima exterior + infiltracion
        ach = cfg.get("renovaciones_h", 1.0)
        sp = -ach / 3600.0 * RHO_AIRE
        rows_su = [(r[0], r[1] - 298.15) for r in self.clima]
        su = "table\n        (\n" + "\n".join(
            f"            ({t:.0f} {-sp * CP_AIRE * d:.5f})" for t, d in rows_su) + "\n        )"
        _w(C, "constant/aire/fvOptions", f"""// Aire exterior: temperatura impuesta por el clima (perfil ASHRAE,
// Tmax={cfg['clima']['Tmax']} C, Tmin={cfg['clima']['Tmin']} C).
climaExterior
{{
    type            fixedTemperatureConstraint;
    selectionMode   cellSet;
    cellSet         exterior;
    mode            uniform;
    temperature     {_tabla(self.clima, 1)};
}}

// Infiltracion / ventilacion: {ach} renovaciones por hora del aire interior
infiltracion
{{
    type            scalarSemiImplicitSource;
    selectionMode   cellSet;
    cellSet         interior;
    volumeMode      specific;
    sources
    {{
        h
        {{
            explicit {su};
            implicit constant {sp:.6e};
        }}
    }}
}}
""")
        # --- topoSet: interior / exterior
        boxes = "\n".join(
            f"""    {{ name interior; type cellSet; action {'new' if n == 0 else 'add'}; source boxToCell; box ({b[0][0]} {b[0][1]} {b[0][2]}) ({b[1][0]} {b[1][1]} {b[1][2]}); }}"""
            for n, b in enumerate(cfg["interior"]))
        _w(C, "system/aire/topoSetDict", f"""actions
(
{boxes}
    {{ name exterior; type cellSet; action new; source cellToCell; set interior; }}
    {{ name exterior; type cellSet; action invert; }}
);
""")
        # --- changeDictionary: grupo viewFactorWall
        bnd = "\n".join(
            f"        aire_to_{z} {{ inGroups 2(wall viewFactorWall); }}" for z in vec)
        _w(C, "system/aire/changeDictionaryDict", f"""dictionaryReplacement
{{
    boundary
    {{
        CIELO {{ inGroups 2(wall viewFactorWall); }}
        LATERALES {{ inGroups 2(wall viewFactorWall); }}
{bnd}
    }}
}}
""")
        _w(C, "system/aire/fvSchemes", """ddtSchemes { default Euler; }
gradSchemes { default Gauss linear; }
divSchemes
{
    default         none;
    div(phi,U)      Gauss upwind;
    div(phi,h)      Gauss upwind;
    div(phi,K)      Gauss upwind;
    div(phi,k)      Gauss upwind;
    div(phi,epsilon) Gauss upwind;
    div(((rho*nuEff)*dev2(T(grad(U))))) Gauss linear;
}
laplacianSchemes { default Gauss linear corrected; }
interpolationSchemes { default linear; }
snGradSchemes { default corrected; }
""")
        _w(C, "system/aire/fvSolution", """solvers
{
    "rho.*"   { solver diagonal; }
    "p_rgh.*" { solver PCG; preconditioner DIC; tolerance 1e-7; relTol 0; }
    "(U|h|k|epsilon).*"
    {
        solver          PBiCGStab;
        preconditioner  DILU;
        tolerance       1e-7;
        relTol          0;
    }
}

PIMPLE
{
    frozenFlow          yes;   // modo rapido: solo energia + radiacion
    momentumPredictor   no;
    nCorrectors         1;
    nNonOrthogonalCorrectors 0;
    pRefCell            0;
    pRefValue           1e5;
}

// qr se calcula con la T de superficie de la iteracion anterior: en caras
// de alta emisividad sobre capas poco conductoras (paneles, steel frame)
// esa iteracion explicita oscila; se relaja el flujo radiativo.
relaxationFactors { equations { ".*" 1; } fields { qr 0.5; } }
""")

        # --- campos iniciales
        def campo(nombre, dim, interno, walls, extra, cls="volScalarField"):
            b = "".join(f"    {p}\n    {{\n{txt}    }}\n" for p, txt in extra) + \
                "".join(f"    aire_to_{z}\n    {{\n{walls(z)}    }}\n" for z in vec)
            _w(C, f"0.orig/aire/{nombre}",
               f"dimensions      {dim};\n\ninternalField   {interno};\n\n"
               f"boundaryField\n{{\n{b}}}\n", cls=cls)

        Ttab = _tabla(self.clima, 1).replace("\n", "\n    ")
        Tsky = _tabla(self.clima, 2).replace("\n", "\n    ")
        campo("T", "[0 0 0 1 0 0 0]", f"uniform {T0:.2f}",
              lambda z: f"""        type            compressible::turbulentTemperatureRadCoupledMixed;
        Tnbr            T;
        kappaMethod     fluidThermo;
        qr              qr;
        qrNbr           none;
        value           uniform {T0:.2f};
""",
              [("CIELO", f"        type uniformFixedValue;\n        uniformValue {Tsky};\n        value uniform {T0:.2f};\n"),
               ("LATERALES", f"        type uniformFixedValue;\n        uniformValue {Ttab};\n        value uniform {T0:.2f};\n")])
        ext = [(p, "        type calculated;\n        value uniform 0;\n") for p in ("CIELO", "LATERALES")]
        campo("qr", "[1 0 -3 0 0 0 0]", "uniform 0",
              lambda z: "        type greyDiffusiveRadiationViewFactor;\n        qro uniform 0;\n        value uniform 0;\n",
              [(p, "        type greyDiffusiveRadiationViewFactor;\n        qro uniform 0;\n        value uniform 0;\n")
               for p in ("CIELO", "LATERALES")])

        def alphat_w(z):
            lado = cfg["regiones"][z].get("lado", "int")
            a = H_CONV[lado] * (DELTA_PIEL / 2) / CP_AIRE - alpha_lam
            return (f"        // h_conv = {H_CONV[lado]} W/m2K ({lado})\n"
                    f"        type fixedValue;\n        value uniform {a:.4e};\n")
        campo("alphat", "[1 -1 -1 0 0 0 0]", f"uniform {alphat_bulk:.4e}", alphat_w,
              [(p, "        type fixedValue;\n        value uniform 0;\n") for p in ("CIELO", "LATERALES")])
        wall_nut = "        type nutkWallFunction;\n        value uniform 0;\n"
        campo("nut", "[0 2 -1 0 0 0 0]", f"uniform {nut:.4e}", lambda z: wall_nut,
              [(p, wall_nut) for p in ("CIELO", "LATERALES")])
        wk = f"        type kqRWallFunction;\n        value uniform {k0};\n"
        campo("k", "[0 2 -2 0 0 0 0]", f"uniform {k0}", lambda z: wk,
              [(p, wk) for p in ("CIELO", "LATERALES")])
        we = f"        type epsilonWallFunction;\n        value uniform {eps0:.4e};\n"
        campo("epsilon", "[0 2 -3 0 0 0 0]", f"uniform {eps0:.4e}", lambda z: we,
              [(p, we) for p in ("CIELO", "LATERALES")])
        wu = "        type noSlip;\n"
        campo("U", "[0 1 -1 0 0 0 0]", "uniform (0 0 0)", lambda z: wu,
              [(p, wu) for p in ("CIELO", "LATERALES")], cls="volVectorField")
        wp = "        type calculated;\n        value uniform 1e5;\n"
        campo("p", "[1 -1 -2 0 0 0 0]", "uniform 1e5", lambda z: wp,
              [(p, wp) for p in ("CIELO", "LATERALES")])
        wpr = "        type fixedFluxPressure;\n        value uniform 1e5;\n"
        campo("p_rgh", "[1 -1 -2 0 0 0 0]", "uniform 1e5", lambda z: wpr,
              [(p, wpr) for p in ("CIELO", "LATERALES")])

    # ------------------------------------------------------------------
    def _solido(self, z):
        C = self.dir
        r = self.cfg["regiones"][z]
        p = self._props(z)
        T0 = self.T0
        _w(C, f"constant/{z}/thermophysicalProperties", f"""// Sistema: {r['sistema']}  (capa {r.get('capa', 0) + 1} de {r.get('n', 1)})
// Propiedades equivalentes: conservan R = {p['R']:.4f} m2K/W y
// C = {p['C'] / 1e3:.2f} kJ/m2K del tramo de sistema representado.
thermoType
{{
    type            heSolidThermo;
    mixture         pureMixture;
    transport       constIso;
    thermo          hConst;
    equationOfState rhoConst;
    specie          specie;
    energy          sensibleEnthalpy;
}}

mixture
{{
    specie          {{ molWeight 50; }}
    transport       {{ kappa {p['k']:.6g}; }}
    thermodynamics  {{ Hf 0; Cp {p['cp']:.6g}; }}
    equationOfState {{ rho {p['rho']:.6g}; }}
}}
""")
        _w(C, f"constant/{z}/radiationProperties",
           "radiation off;\nradiationModel none;\n")
        if "fuente_W" in r:
            tab = "table\n            (\n" + "\n".join(
                f"                ({t:.0f} {q:.1f})" for t, q in r["fuente_W"]) + "\n            )"
            _w(C, f"constant/{z}/fvOptions", f"""// Carga interna (maquinas): potencia total [W] segun horario de trabajo
cargaInterna
{{
    type            scalarSemiImplicitSource;
    selectionMode   all;
    volumeMode      absolute;
    sources
    {{
        h
        {{
            explicit {tab};
            implicit none;
        }}
    }}
}}
""")
        _w(C, f"system/{z}/fvSchemes", """ddtSchemes { default Euler; }
gradSchemes { default Gauss linear; }
divSchemes { default none; }
laplacianSchemes { default none; laplacian(alpha,h) Gauss linear corrected; }
interpolationSchemes { default linear; }
snGradSchemes { default corrected; }
""")
        _w(C, f"system/{z}/fvSolution", """solvers
{
    "h.*" { solver PCG; preconditioner DIC; tolerance 1e-8; relTol 0; minIter 1; }
}
PIMPLE { nNonOrthogonalCorrectors 0; }
relaxationFactors { equations { h 1; } }
""")
        b = ""
        for v in self.vecinos(z):
            qrn = "qr" if v == "aire" else "none"
            b += f"""    {z}_to_{v}
    {{
        type            compressible::turbulentTemperatureRadCoupledMixed;
        Tnbr            T;
        kappaMethod     solidThermo;
        qrNbr           {qrn};
        qr              none;
        value           uniform {T0:.2f};
    }}
"""
        if z == "terreno":
            b += f"""    TERRENO_FONDO   // temperatura del suelo profundo (media anual)
    {{
        type            fixedValue;
        value           uniform {self.cfg.get('T_suelo', 292.0)};
    }}
    TERRENO_LATERAL
    {{
        type            zeroGradient;
    }}
"""
        _w(C, f"0.orig/{z}/T", f"dimensions [0 0 0 1 0 0 0];\n\ninternalField uniform {T0:.2f};\n\nboundaryField\n{{\n{b}}}\n",
           cls="volScalarField")
        _w(C, f"0.orig/{z}/p", "dimensions [1 -1 -2 0 0 0 0];\n\ninternalField uniform 1e5;\n\nboundaryField\n{\n    \".*\" { type calculated; value uniform 1e5; }\n}\n",
           cls="volScalarField")

    # ------------------------------------------------------------------
    def _scripts(self):
        C = self.dir
        pre = """#!/bin/sh
cd "${0%/*}" || exit
. ${WM_PROJECT_DIR:?}/bin/tools/RunFunctions
#------------------------------------------------------------------------------
# La malla (constant/polyMesh + cellZones) la genera simtermica.
runApplication checkMesh
runApplication splitMeshRegions -cellZonesOnly -overwrite
rm -rf 0 && cp -r 0.orig 0
runApplication -s aire changeDictionary -region aire -subDict dictionaryReplacement
runApplication -s aire topoSet -region aire
runApplication -s aire faceAgglomerate -region aire -dict constant/viewFactorsDict
# (FOAM_SIGFPE=false: en v2406 la etapa de rayos CGAL dispara una FPE benigna)
FOAM_SIGFPE=false runApplication -s aire viewFactorsGen -region aire
#------------------------------------------------------------------------------
"""
        run = """#!/bin/sh
cd "${0%/*}" || exit
. ${WM_PROJECT_DIR:?}/bin/tools/RunFunctions
#------------------------------------------------------------------------------
[ -d constant/aire/polyMesh ] || ./Allrun.pre
if [ "$1" = "-parallel" ]; then
    runApplication decomposePar -allRegions
    runParallel $(getApplication)
    runApplication reconstructPar -allRegions
else
    runApplication $(getApplication)
fi
touch caso.foam
#------------------------------------------------------------------------------
"""
        clean = """#!/bin/sh
cd "${0%/*}" || exit
rm -rf 0 [1-9]* processor* postProcessing log.* constant/*/polyMesh \\
       constant/*/F constant/*/finalAgglom constant/*/mapDist \\
       constant/*/globalFaceFaces constant/*/visibleFaceFaces
"""
        for n, t in (("Allrun.pre", pre), ("Allrun", run), ("Allclean", clean)):
            p = os.path.join(C, n)
            with open(p, "w") as fh:
                fh.write(t)
            os.chmod(p, 0o755)
        open(os.path.join(C, "caso.foam"), "w").close()
