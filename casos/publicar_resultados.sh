#!/bin/bash
# Publica en GitHub Pages cada caso nuevo que se exporta a docs/data
# (el exportador escribe casos.js al final, por eso se espera a ese archivo).
cd "$(dirname "$0")/.." || exit 1
fin=$(( $(date +%s) + ${1:-21600} ))
while [ "$(date +%s)" -lt "$fin" ]; do
    if [ -n "$(git status --porcelain docs/data)" ]; then
        sleep 20   # dejar terminar la escritura del exportador
        git add docs/data
        casos=$(git diff --cached --name-only docs/data | grep datos.js | cut -d/ -f3 | tr '\n' ' ')
        git commit -q -m "Resultados: ${casos:-actualizacion}

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>" && git push -q && echo "$(date +%H:%M) publicado: $casos"
    fi
    sleep 60
done
