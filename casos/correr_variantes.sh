#!/bin/bash
# Genera, corre y exporta al visor web varias variantes en paralelo.
# Uso: casos/correr_variantes.sh vivienda:oscuro vivienda:aislado nave:chapa_aislada ...
cd "$(dirname "$0")/.." || exit 1
source /usr/lib/openfoam/openfoam2406/etc/bashrc
# libreria de radiacion con la hora solar corregida (ver simtermica/openfoam)
[ -f "$FOAM_USER_LIBBIN/libradiationModels.so" ] || simtermica/openfoam/compilar_radiacion.sh > /dev/null

correr() {
    tipo=${1%%:*}; var=${1##*:}
    if [ "$tipo" = vivienda ]; then
        script=casos/vivienda_litoral.py; dir=Casos/VivendaLitoral_Inercia_$var
    else
        script=casos/nave_industrial.py; dir=Casos/NaveIndustrial_$var
    fi
    rm -rf "$dir"
    python3 $script "$var" > /dev/null || return 1
    (cd "$dir" && ./Allrun > log.Allrun 2>&1) || { echo "FALLO $1"; return 1; }
    grep -q "^End" "$dir/log.chtMultiRegionFoam" || { echo "FALLO solver $1"; return 1; }
    python3 casos/exportar_web.py "$tipo" "$var" | tail -1
}

for c in "$@"; do correr "$c" & done
wait
echo "listo"
