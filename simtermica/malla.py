"""
Malla cartesiana (producto tensorial) con zonas de celdas por cajas.
Escribe constant/polyMesh (points, faces, owner, neighbour, boundary,
cellZones) listo para `splitMeshRegions -cellZones -overwrite`.
"""
import math
import os
import numpy as np


def _lineas(duros, dom, bbox, h_in, h_out, piel=0.1):
    """Coordenadas de malla en una direccion."""
    lo, hi = dom
    b0, b1 = bbox
    pts = set(round(x, 6) for x in duros if lo <= x <= hi)
    pts |= {lo, hi}
    duros_arr = np.array(sorted(pts))
    # celdas "piel" de espesor `piel` a ambos lados de cada superficie
    piel_pts = set()
    for s in duros_arr:
        for c in (s - piel, s + piel):
            if lo < c < hi and np.min(np.abs(duros_arr - c)) > 0.5 * piel:
                piel_pts.add(round(c, 6))
    # crecimiento geometrico fuera del edificio
    for d in (0.4, 0.9, 1.6, 2.6, 4.0, 6.0, 8.5, 11.5, 15.0, 20.0):
        for c in (b0 - d, b1 + d):
            if lo < c < hi:
                piel_pts.add(round(c, 6))
    pts = np.array(sorted(pts | piel_pts))
    out = [pts[0]]
    for a, b in zip(pts[:-1], pts[1:]):
        m = 0.5 * (a + b)
        dist = max(b0 - m, m - b1, 0.0)
        h = min(h_out, h_in + 0.35 * dist)
        n = max(1, math.ceil((b - a) / h - 1e-9))
        out += list(np.linspace(a, b, n + 1)[1:])
    out = np.array(out)
    keep = np.concatenate([[True], np.diff(out) > 1e-4])
    return out[keep]


class Malla:
    def __init__(self, dominio, bbox, cajas, h_in=0.25, h_out=1.5,
                 zona_defecto=lambda z: "terreno" if z < 0 else "aire",
                 lineas_extra=((), (), ())):
        """
        dominio : ((x0,x1),(y0,y1),(z0,z1))
        bbox    : caja del edificio ((x0,x1),(y0,y1),(z0,z1)) para refinar
        cajas   : lista ordenada [(zona, (x0,y0,z0), (x1,y1,z1)), ...]
                  (las posteriores sobreescriben a las anteriores)
        """
        self.cajas = cajas
        duros = [set(e) for e in lineas_extra]
        for _, p0, p1 in cajas:
            for d in range(3):
                duros[d] |= {p0[d], p1[d]}
        self.x, self.y, self.z = (
            _lineas(duros[d], dominio[d], bbox[d], h_in, h_out)
            for d in range(3))
        self.nx, self.ny, self.nz = len(self.x) - 1, len(self.y) - 1, len(self.z) - 1
        xc = 0.5 * (self.x[1:] + self.x[:-1])
        yc = 0.5 * (self.y[1:] + self.y[:-1])
        zc = 0.5 * (self.z[1:] + self.z[:-1])
        Z, Y, X = np.meshgrid(zc, yc, xc, indexing="ij")   # [k,j,i]
        self.zonas = []
        zid = np.empty(X.shape, dtype=np.int32)
        for k in range(self.nz):
            zid[k] = self._id(zona_defecto(zc[k]))
        for zona, p0, p1 in cajas:
            m = ((X > p0[0]) & (X < p1[0]) & (Y > p0[1]) & (Y < p1[1])
                 & (Z > p0[2]) & (Z < p1[2]))
            zid[m] = self._id(zona)
        self.zid = zid
        self.ncells = zid.size

    def _id(self, nombre):
        if nombre not in self.zonas:
            self.zonas.append(nombre)
        return self.zonas.index(nombre)

    # ------------------------------------------------------------------
    def adyacencias(self):
        """Pares de zonas que comparten caras -> patches 'a_to_b'."""
        pares = set()
        z = self.zid
        for a, b in ((z[:, :, :-1], z[:, :, 1:]), (z[:, :-1, :], z[:, 1:, :]),
                     (z[:-1], z[1:])):
            m = a != b
            for p, q in set(zip(a[m].ravel().tolist(), b[m].ravel().tolist())):
                pares.add((self.zonas[p], self.zonas[q]))
                pares.add((self.zonas[q], self.zonas[p]))
        return pares

    def zonas_en_borde(self):
        """Zonas presentes en cada borde exterior del dominio."""
        z = self.zid
        lat = set(np.unique(np.concatenate([
            z[:, :, 0].ravel(), z[:, :, -1].ravel(),
            z[:, 0, :].ravel(), z[:, -1, :].ravel()])).tolist())
        return dict(
            lat={self.zonas[i] for i in lat},
            top={self.zonas[i] for i in np.unique(z[-1]).tolist()},
            bot={self.zonas[i] for i in np.unique(z[0]).tolist()})

    # ------------------------------------------------------------------
    def escribir(self, caso, patch_lateral):
        """patch_lateral(zona) -> nombre del patch en los bordes laterales."""
        nx, ny, nz = self.nx, self.ny, self.nz
        P = lambda i, j, k: i + j * (nx + 1) + k * (nx + 1) * (ny + 1)
        d = os.path.join(caso, "constant", "polyMesh")
        os.makedirs(d, exist_ok=True)

        # ---- puntos
        Z, Y, X = np.meshgrid(self.z, self.y, self.x, indexing="ij")
        pts = np.stack([X.ravel(), Y.ravel(), Z.ravel()], 1)

        k, j, i = np.meshgrid(np.arange(nz), np.arange(ny), np.arange(nx),
                              indexing="ij")
        i, j, k = i.ravel(), j.ravel(), k.ravel()
        c = i + j * nx + k * nx * ny

        def fx(i, j, k):  # cara normal +x en plano i
            return np.stack([P(i, j, k), P(i, j + 1, k), P(i, j + 1, k + 1),
                             P(i, j, k + 1)], 1)

        def fy(i, j, k):
            return np.stack([P(i, j, k), P(i, j, k + 1), P(i + 1, j, k + 1),
                             P(i + 1, j, k)], 1)

        def fz(i, j, k):
            return np.stack([P(i, j, k), P(i + 1, j, k), P(i + 1, j + 1, k),
                             P(i, j + 1, k)], 1)

        # ---- caras internas (orden: owner creciente, luego vecino creciente)
        F = np.full((self.ncells, 3, 4), -1, dtype=np.int64)
        N = np.full((self.ncells, 3), -1, dtype=np.int64)
        m = i < nx - 1
        F[c[m], 0] = fx(i[m] + 1, j[m], k[m]); N[c[m], 0] = c[m] + 1
        m = j < ny - 1
        F[c[m], 1] = fy(i[m], j[m] + 1, k[m]); N[c[m], 1] = c[m] + nx
        m = k < nz - 1
        F[c[m], 2] = fz(i[m], j[m], k[m] + 1); N[c[m], 2] = c[m] + nx * ny
        own = np.repeat(c, 3).reshape(-1, 3)
        ok = N >= 0
        faces_int = F[ok]
        owner_int = own[ok]
        neigh_int = N[ok]

        # ---- caras de borde, agrupadas por patch
        zid = self.zid.ravel()
        grupos = {}

        def add(nombre, caras, owners):
            g = grupos.setdefault(nombre, ([], []))
            g[0].append(caras); g[1].append(owners)

        lados = [
            (i == 0, lambda m: fx(i[m], j[m], k[m])[:, ::-1]),
            (i == nx - 1, lambda m: fx(i[m] + 1, j[m], k[m])),
            (j == 0, lambda m: fy(i[m], j[m], k[m])[:, ::-1]),
            (j == ny - 1, lambda m: fy(i[m], j[m] + 1, k[m])),
        ]
        for mask, fn in lados:
            for zn, zname in enumerate(self.zonas):
                mm = mask & (zid == zn)
                if mm.any():
                    add(patch_lateral(zname), fn(mm), c[mm])
        mm = k == 0
        add("TERRENO_FONDO", fz(i[mm], j[mm], k[mm])[:, ::-1], c[mm])
        mm = k == nz - 1
        add("CIELO", fz(i[mm], j[mm], k[mm] + 1), c[mm])

        faces_b, owner_b, patches = [], [], []
        start = len(faces_int)
        for nombre, (fl, ol) in grupos.items():
            f = np.concatenate(fl); o = np.concatenate(ol)
            faces_b.append(f); owner_b.append(o)
            patches.append((nombre, start, len(f)))
            start += len(f)
        faces = np.concatenate([faces_int] + faces_b)
        owner = np.concatenate([owner_int] + owner_b)

        def hdr(cls, obj, note=""):
            return ("FoamFile\n{\n    version 2.0;\n    format ascii;\n"
                    f"    class {cls};\n{note}    location \"constant/polyMesh\";\n"
                    f"    object {obj};\n}}\n\n")

        note = (f'    note "nPoints:{len(pts)} nCells:{self.ncells} '
                f'nFaces:{len(faces)} nInternalFaces:{len(faces_int)}";\n')
        with open(os.path.join(d, "points"), "w") as fh:
            fh.write(hdr("vectorField", "points"))
            fh.write(f"{len(pts)}\n(\n")
            fh.write("\n".join(f"({a:.6g} {b:.6g} {cc:.6g})" for a, b, cc in pts))
            fh.write("\n)\n")
        with open(os.path.join(d, "faces"), "w") as fh:
            fh.write(hdr("faceList", "faces"))
            fh.write(f"{len(faces)}\n(\n")
            fh.write("\n".join("4(%d %d %d %d)" % tuple(f) for f in faces.tolist()))
            fh.write("\n)\n")
        for nombre, arr in (("owner", owner), ("neighbour", neigh_int)):
            with open(os.path.join(d, nombre), "w") as fh:
                fh.write(hdr("labelList", nombre, note))
                fh.write(f"{len(arr)}\n(\n")
                fh.write("\n".join(map(str, arr.tolist())))
                fh.write("\n)\n")
        with open(os.path.join(d, "boundary"), "w") as fh:
            fh.write(hdr("polyBoundaryMesh", "boundary"))
            fh.write(f"{len(patches)}\n(\n")
            for nombre, s, n in patches:
                grupo = ("    inGroups 2(wall viewFactorWall);\n"
                         if nombre in ("CIELO", "LATERALES") else "")
                fh.write(f"{nombre}\n{{\n    type wall;\n{grupo}"
                         f"    nFaces {n};\n    startFace {s};\n}}\n")
            fh.write(")\n")
        with open(os.path.join(d, "cellZones"), "w") as fh:
            fh.write(hdr("regIOobject", "cellZones"))
            fh.write(f"{len(self.zonas)}\n(\n")
            for zn, zname in enumerate(self.zonas):
                cel = np.nonzero(zid == zn)[0]
                fh.write(f"{zname}\n{{\n    type cellZone;\ncellLabels List<label> "
                         f"{len(cel)}\n(\n")
                fh.write("\n".join(map(str, cel.tolist())))
                fh.write("\n)\n;\n}\n")
            fh.write(")\n")
        return [p[0] for p in patches]

    def resumen(self):
        cnt = np.bincount(self.zid.ravel(), minlength=len(self.zonas))
        s = f"Malla {self.nx} x {self.ny} x {self.nz} = {self.ncells} celdas\n"
        for zn, n in zip(self.zonas, cnt):
            s += f"   {zn:14s} {n:8d}\n"
        return s
