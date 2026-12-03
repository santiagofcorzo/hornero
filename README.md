# Proyecto IO 2026 – Simulación térmica de edificios (casos demostrativos)

Dos casos para **mostrar las capacidades** del software que se propone
desarrollar. Están armados sobre OpenFOAM v2406 (`chtMultiRegionFoam`) y
usan el mismo modelo solar de las corridas previas (`VivendaLitoral`:
seguimiento solar en Santa Fe, `fairWeather` con A=1163.3, B=0.2095,
C=0.1268, y `viewFactor` para el infrarrojo).

| | Caso 1 – Vivienda litoral | Caso 2 – Nave industrial |
|---|---|---|
| Planta | 12 × 9 m, galería al Norte, 2 dormitorios, baño, estar-comedor, cocina | 40 × 20 m, h = 7 m, oficina interior, 3 máquinas |
| Envolvente | muros de 0,30 m en **3 capas** (ext/media/int), losa de 0,20 m en **2 capas**, piso, tabiques, vidrios | zócalo de bloques + cerramiento y cubierta en 2 capas, lucernarios, portones, platea |
| Regiones sólidas (con inercia) | 11 | 14 |
| Celdas | ~420 k | ~590 k |
| Variantes | `base`, `oscuro`, `aislado`, `liviano` | `chapa_sola`, `chapa_aislada`, `panel_PUR_blanco` |

## Qué resuelve cada caso

1. **Radiación solar exterior e interior.** La radiación directa y difusa
   sigue la posición del sol. Los vidrios y lucernarios son
   *transparentes* para el rayo solar: el sol que entra por las ventanas
   pega en pisos y muros interiores, con la sombra de la galería, los
   aleros y los propios muros.
2. **Intercambio infrarrojo** (factores de vista) entre todas las
   superficies, tanto exteriores como interiores, y con el cielo. La
   temperatura de cielo sale de la fórmula de Swinbank.
3. **Inercia térmica.** Cada muro, losa, piso, tabique y el terreno es una
   región sólida con conducción transitoria. El amortiguamiento y el
   retardo de la onda térmica se ven en las sondas de cada capa.
4. **Revestimientos y sistemas constructivos como datos.**
   `simtermica/materiales.py` reúne:
   * `SISTEMAS`: el paquete de capas reales (chapa de 0,5 mm, EPS,
     revoques…). Se *homogeneiza* sobre las capas de malla conservando la
     resistencia R y la capacidad C por m², así que cambiar el sistema no
     obliga a cambiar la malla.
   * `REVESTIMIENTOS`: la absortancia solar α y la emisividad IR ε de cada
     terminación (revoque blanco, pintura oscura, membrana
     reflectiva, chapa galvanizada, foil de aluminio…).
5. **Clima y uso.** La temperatura exterior sigue el perfil horario
   ASHRAE, con infiltración en renovaciones por hora y cargas internas
   (máquinas de 10 kW, de 7 a 17 h).

### Modelo de aire (modo rápido)

Para poder simular varios días en minutos, el flujo de aire queda
congelado (`frozenFlow`):

* el aire exterior se impone con el clima (`fixedTemperatureConstraint`);
* el aire interior está bien mezclado, con una conductividad efectiva;
* la convección en cada superficie se impone con `alphat` fijo:
  h = 12 W/m²K afuera y 3 W/m²K adentro.

La radiación, la conducción y la inercia se resuelven en forma completa. El
siguiente paso natural del proyecto es un modo CFD con flujo boyante, para
estratificación en naves y ventilación natural.

## Uso

```bash
source /usr/lib/openfoam/openfoam2406/etc/bashrc

python3 casos/vivienda_litoral.py base         # genera Casos/VivendaLitoral_Inercia_base
Casos/VivendaLitoral_Inercia_base/Allrun       # malla→regiones→factores de vista→solver
python3 casos/graficar.py vivienda base        # figura resultados_base.png

python3 casos/nave_industrial.py chapa_sola
Casos/NaveIndustrial_chapa_sola/Allrun         # (o Allrun -parallel)
python3 casos/graficar.py nave chapa_sola
```

Se simulan 3 días iguales (21 de enero, 33/21 °C) y se analiza el
tercero, que ya está en régimen periódico. En serie, cada corrida tarda del
orden de 15 a 30 minutos. Para visualizar: `paraFoam -builtin` sobre
`caso.foam` (todas las regiones).

## Hornero – visor web (prototipo de interfaz gráfica)

> **Hornero: simulación de edificios, del plano al modelo.**


`docs/` es un sitio estático (three.js, sin compilación) listo para GitHub
Pages. Permite:

* rotar, hacer zoom y desplazar el dominio;
* prender y apagar cada capa o región: muro exterior, medio e interior,
  losa, terreno, vidrios… (se ven α y ε de cada revestimiento);
* mover planos de corte X/Y/Z con el campo completo de temperatura
  (sólidos y, opcionalmente, aire) y recortar la geometría con ellos;
* recorrer las 24 h del día periódico, con la posición del sol;
* leer T, el sistema constructivo y el revestimiento al pasar el mouse;
* graficar la evolución diaria de las sondas;
* ver los campos suavizados (promedio de celdas en vértices, por región) o por celda;
* elegir la escala de color: arcoíris tipo ParaView, secuencial o divergente, con ajuste automático de rango.

Funciona abriendo `docs/index.html` con doble clic (sin servidor ni internet:
three.js está en `docs/lib/` y los datos se cargan como `data/<caso>/datos.js`).

```bash
python3 casos/exportar_web.py vivienda base     # -> docs/data/<caso>/ (~7 MB, uint8)
python3 casos/exportar_web.py nave chapa_sola
cd docs && python3 -m http.server 8000           # abrir http://localhost:8000
```

## Estructura

```
simtermica/          prototipo del generador (el "software")
  materiales.py      materiales IRAM 11601, sistemas constructivos, revestimientos
  malla.py           malla cartesiana por cajas -> polyMesh + cellZones
  caso.py            regiones, BCs, radiación, clima, fvOptions, sondas, scripts
casos/
  vivienda_litoral.py   geometría + variantes del caso 1
  nave_industrial.py    geometría + variantes del caso 2
  graficar.py           figuras de resultados (PNG)
  exportar_web.py       resultados -> datos del visor web
docs/                 visor 3D (index.html, app.js, style.css, data/)
Casos/               casos OpenFOAM generados
```

## Notas técnicas

* `viewFactorsGen` (v2406) dispara una FPE benigna en la etapa de rayos
  CGAL, por eso se corre con `FOAM_SIGFPE=false`. Además hay que correr
  antes `faceAgglomerate`.
* `splitMeshRegions -cellZonesOnly`: así el aire interior y el exterior
  quedan en una sola región, y el rayo solar que entra por una ventana
  "ve" las sombras exteriores.
* La transmitancia de los vidrios es τ = 1 (tipo `transparent` de v2406).
  Un modelo τ(θ) es parte del desarrollo propuesto.
* No se usan `thicknessLayers` en las interfaces: combinados con `qr`, cada
  lado del acople recibe una fracción distinta del flujo radiativo y el
  balance de energía no cierra.
