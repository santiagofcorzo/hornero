#!/bin/bash
# Compila una copia de libradiationModels (OpenFOAM v2406) con la correccion
# de la hora solar (solarCalculator_hora.patch) en $FOAM_USER_LIBBIN, que tiene
# prioridad sobre la libreria del sistema.
#
# Error corregido: con sunDirectionModel tracking, la hora solar AST crece sin
# limite con el tiempo de simulacion; desde el segundo dia H > 0 siempre, por lo
# que el sol queda del lado Oeste tambien por la manana.
set -e
source /usr/lib/openfoam/openfoam2406/etc/bashrc
cd "$(dirname "$0")"
rm -rf radiation && cp -r "$FOAM_SRC/thermophysicalModels/radiation" radiation
rm -rf radiation/Make/linux64* radiation/lnInclude
patch -d radiation -p1 < solarCalculator_hora.patch
sed -i 's|^LIB = $(FOAM_LIBBIN)/|LIB = $(FOAM_USER_LIBBIN)/|' radiation/Make/files
(cd radiation && WM_NCOMPPROCS=8 wmake -j libso)
