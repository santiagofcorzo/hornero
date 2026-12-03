// Hornero – simulación de edificios, del plano al modelo
// Visor web de resultados (three.js, sin build)
// Script clasico (sin modulos) para que funcione abriendo index.html con
// doble clic (file://). three.js r147 local en lib/.
(function () {
const OrbitControls = THREE.OrbitControls;

const $ = (id) => document.getElementById(id);
const SERIES = ['#257de0', '#f47230', '#00b894', '#f2a600', '#ee7fac', '#008a17', '#6a4ce2', '#ec4647'];
const RAMPA_SEQ = ['#fdf1e4', '#fbd3a8', '#f7a76a', '#ee7a3a', '#d3531a', '#a83a10', '#6e2408'];
const RAMPA_RNB = ['#30123b', '#4662d7', '#36aaf9', '#1ae4b6', '#72fe5e', '#c8ef34', '#faba39', '#f66b19', '#ca2a04', '#7a0403'];
const RAMPA_DIV = ['#0d4fa3', '#3f86d9', '#9cc3ee', '#ececec', '#f6b48c', '#e8703a', '#b33e0e'];
const NOMBRES = {
  muroE: 'Muro ext. – capa exterior', muroM: 'Muro ext. – capa media', muroI: 'Muro ext. – capa interior',
  losaE: 'Losa – capa superior', losaI: 'Losa – capa inferior', alero: 'Losa de galería',
  columnas: 'Columnas', tabiques: 'Tabiques', piso: 'Piso', vidrios: 'Vidrios', terreno: 'Terreno',
  zocaloE: 'Zócalo – capa ext.', zocaloI: 'Zócalo – capa int.', cerramE: 'Cerramiento – capa ext.',
  cerramI: 'Cerramiento – capa int.', cubiertaE: 'Cubierta – capa ext.', cubiertaI: 'Cubierta – capa int.',
  lucernarios: 'Lucernarios', portones: 'Portones', platea: 'Platea', losaOficina: 'Losa oficina',
  maquinas: 'Máquinas (carga interna)',
};

// ---------------------------------------------------------------- escena
const vista = $('vista');
const renderer = new THREE.WebGLRenderer({ antialias: true });
renderer.setPixelRatio(Math.min(window.devicePixelRatio, 1.5));
renderer.localClippingEnabled = true;
renderer.setClearColor(0xffffff);
vista.appendChild(renderer.domElement);
const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(40, 1, 0.1, 2000);
const controls = new OrbitControls(camera, renderer.domElement);
controls.enableDamping = true;
controls.dampingFactor = 0.25;
controls.rotateSpeed = 0.9;
controls.zoomSpeed = 1.4;
let redibujar = true;
const pedirRender = () => { redibujar = true; };
controls.addEventListener('change', pedirRender);
scene.add(new THREE.AmbientLight(0xffffff, 0.78));
const sunLight = new THREE.DirectionalLight(0xffffff, 0.35);
scene.add(sunLight);
const sunGroup = new THREE.Group();
scene.add(sunGroup);

function resize() {
  const r = vista.getBoundingClientRect();
  renderer.setSize(r.width, r.height);
  camera.aspect = r.width / r.height;
  camera.updateProjectionMatrix();
  redibujar = true;
}
window.addEventListener('resize', resize);

// modelo (x Este, y Norte, z arriba) -> three (x, z, -y)
const P = (x, y, z) => [x, z, -y];

// ---------------------------------------------------------------- estado
const S = {
  meta: null, zon: null, T: null, nx: 0, ny: 0, nz: 0, N: 0, frame: 15,
  mallas: {}, cortes: {}, clip: [], lut: null, sondasSel: new Set(), graf: 'sondas', trmMesh: null,
};

const idx = (i, j, k) => i + S.nx * (j + S.ny * k);
const Tcel = (c, f = S.frame) => S.meta.T0 + S.meta.dT * S.T[f * S.N + c];

// ---------------------------------------------------------------- color
function hex2rgb(h) { const n = parseInt(h.slice(1), 16); return [(n >> 16) / 255, ((n >> 8) & 255) / 255, (n & 255) / 255]; }
function rampa(stops, t) {
  t = Math.min(1, Math.max(0, t));
  const s = t * (stops.length - 1), i = Math.min(stops.length - 2, Math.floor(s)), f = s - i;
  const a = hex2rgb(stops[i]), b = hex2rgb(stops[i + 1]);
  return [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f, a[2] + (b[2] - a[2]) * f];
}
function colorT(T) {
  const lo = +$('tmin').value, hi = +$('tmax').value;
  if ($('modo').value === 'rnb') return rampa(RAMPA_RNB, (T - lo) / (hi - lo));
  if ($('modo').value === 'seq') return rampa(RAMPA_SEQ, (T - lo) / (hi - lo));
  const ref = +$('tref').value, span = Math.max(hi - ref, ref - lo, 0.1);
  return rampa(RAMPA_DIV, 0.5 + (T - ref) / (2 * span));
}
function construirLUT() {           // escala de color como textura 1D
  const lo = +$('tmin').value, hi = +$('tmax').value, n = 512;
  const d = new Uint8Array(4 * n);
  for (let x = 0; x < n; x++) {
    const c = colorT(lo + (hi - lo) * (x + 0.5) / n);
    d.set([c[0] * 255, c[1] * 255, c[2] * 255, 255], 4 * x);
  }
  if (!S.tex) {
    S.tex = new THREE.DataTexture(d, n, 1, THREE.RGBAFormat);
    S.tex.magFilter = S.tex.minFilter = THREE.LinearFilter;
    S.tex.wrapS = S.tex.wrapT = THREE.ClampToEdgeWrapping;
  } else S.tex.image.data.set(d);
  S.tex.needsUpdate = true;
  dibujarLeyenda();
}
function dibujarLeyenda() {
  const lo = +$('tmin').value, hi = +$('tmax').value;
  const cv = document.createElement('canvas'); cv.width = 256; cv.height = 1;
  const g = cv.getContext('2d');
  for (let x = 0; x < 256; x++) {
    const c = colorT(lo + (hi - lo) * x / 255);
    g.fillStyle = `rgb(${c.map((v) => Math.round(v * 255)).join(',')})`; g.fillRect(x, 0, 1, 1);
  }
  const n = 5, ticks = [...Array(n)].map((_, i) => (lo + (hi - lo) * i / (n - 1)).toFixed(0) + ' °C');
  $('leyenda').innerHTML = '';
  $('leyenda').append(cv);
  $('leyenda').insertAdjacentHTML('beforeend', `<div class="ticks">${ticks.map((t) => `<span>${t}</span>`).join('')}</div>`);
}

// ---------------------------------------------------------------- geometria de regiones
const DIRS = [[-1, 0, 0], [1, 0, 0], [0, -1, 0], [0, 1, 0], [0, 0, -1], [0, 0, 1]];
function quad(d, i, j, k) {        // 4 vertices de la cara d de la celda (i,j,k)
  const { x, y, z } = S.meta;
  const X = [x[i], x[i + 1]], Y = [y[j], y[j + 1]], Z = [z[k], z[k + 1]];
  const a = d >> 1, s = d & 1;
  const v = [], g = [];
  const uv = [[0, 0], [1, 0], [1, 1], [0, 1]];
  for (const [u, w] of uv) {
    let p, q;
    if (a === 0) { p = [X[s], Y[u], Z[w]]; q = [i + s, j + u, k + w]; }
    else if (a === 1) { p = [X[u], Y[s], Z[w]]; q = [i + u, j + s, k + w]; }
    else { p = [X[u], Y[w], Z[s]]; q = [i + u, j + w, k + s]; }
    v.push(P(...p)); g.push(q);
  }
  v.g = g;                          // indices del punto de grilla de cada vertice
  return v;
}

// ---------------------------------------------------------------- campos suavizados
// Cada vertice toma el promedio de las celdas vecinas de la MISMA region
// (equivale a pasar de datos por celda a datos por punto, como en ParaView).
const SIN = 0xFFFFFFFF;
function vecinosPunto(I, J, K, zc, nb, o, plano) {
  let n = 0;
  for (let dk = -1; dk <= 0; dk++) for (let dj = -1; dj <= 0; dj++) for (let di = -1; di <= 0; di++) {
    if (plano === 'x' && di) continue;
    if (plano === 'y' && dj) continue;
    if (plano === 'z' && dk) continue;
    const i = plano === 'x' ? I : I + di, j = plano === 'y' ? J : J + dj, k = plano === 'z' ? K : K + dk;
    if (i < 0 || j < 0 || k < 0 || i >= S.nx || j >= S.ny || k >= S.nz) continue;
    const c = idx(i, j, k);
    if (S.zon[c] === zc) nb[o + n++] = c;
  }
}
// campo de la hora actual con k pasadas de promedio entre celdas vecinas
// de la misma region (suavizado tipo Laplaciano que respeta las interfaces)
function campoActual() {
  const nivel = +$('suave').value, f = S.frame * S.N, N = S.N;
  const key = S.frame + ':' + nivel;
  if (S.campoKey === key) return S.campo;
  let a = new Float32Array(N);
  for (let c = 0; c < N; c++) a[c] = S.meta.T0 + S.meta.dT * S.T[f + c];
  const pasadas = Math.max(0, nivel - 1);
  const { nx, ny, nz, zon } = S, sx = 1, sy = nx, sz = nx * ny;
  for (let p = 0; p < pasadas; p++) {
    const b = new Float32Array(N);
    for (let k = 0; k < nz; k++) for (let j = 0; j < ny; j++) for (let i = 0; i < nx; i++) {
      const c = i + nx * (j + ny * k), z = zon[c];
      let sum = a[c], n = 1;
      if (i > 0 && zon[c - sx] === z) { sum += a[c - sx]; n++; }
      if (i < nx - 1 && zon[c + sx] === z) { sum += a[c + sx]; n++; }
      if (j > 0 && zon[c - sy] === z) { sum += a[c - sy]; n++; }
      if (j < ny - 1 && zon[c + sy] === z) { sum += a[c + sy]; n++; }
      if (k > 0 && zon[c - sz] === z) { sum += a[c - sz]; n++; }
      if (k < nz - 1 && zon[c + sz] === z) { sum += a[c + sz]; n++; }
      b[c] = sum / n;
    }
    a = b;
  }
  S.campo = a; S.campoKey = key;
  return a;
}
function pintar(uv, cel, nb) {       // coordenada de textura = T normalizada
  const lo = +$('tmin').value, hi = +$('tmax').value, inv = 1 / (hi - lo);
  const F = campoActual(), porVertice = +$('suave').value > 0;
  const nv = cel.length * 4;
  for (let v = 0; v < nv; v++) {
    let t;
    if (porVertice) {
      let sum = 0, n = 0;
      for (let r = 0; r < 8; r++) { const c = nb[8 * v + r]; if (c === SIN) break; sum += F[c]; n++; }
      t = n ? sum / n : F[cel[v >> 2]];
    } else t = F[cel[v >> 2]];
    uv[2 * v] = Math.min(1, Math.max(0, (t - lo) * inv)); uv[2 * v + 1] = 0.5;
  }
}

function construirRegiones() {
  for (const m of Object.values(S.mallas)) { scene.remove(m); m.geometry.dispose(); }
  S.mallas = {};
  const { nx, ny, nz, zon } = S;
  const zonas = S.meta.zonas;
  const caras = zonas.map(() => []);
  for (let k = 0; k < nz; k++) for (let j = 0; j < ny; j++) for (let i = 0; i < nx; i++) {
    const c = idx(i, j, k), zc = zon[c];
    if (!zonas[zc].solido) continue;
    for (let d = 0; d < 6; d++) {
      const [di, dj, dk] = DIRS[d];
      const ii = i + di, jj = j + dj, kk = k + dk;
      const fuera = ii < 0 || jj < 0 || kk < 0 || ii >= nx || jj >= ny || kk >= nz;
      if (fuera ? true : zon[idx(ii, jj, kk)] !== zc) caras[zc].push(d, i, j, k);
    }
  }
  zonas.forEach((zi, zc) => {
    if (!zi.solido) return;
    const L = caras[zc], nq = L.length / 4;
    const pos = new Float32Array(nq * 12), nor = new Float32Array(nq * 12);
    const uv = new Float32Array(nq * 8), cel = new Uint32Array(nq);
    const ind = new Uint32Array(nq * 6), nb = new Uint32Array(nq * 32).fill(SIN);
    for (let q = 0; q < nq; q++) {
      const [d, i, j, k] = [L[4 * q], L[4 * q + 1], L[4 * q + 2], L[4 * q + 3]];
      const v = quad(d, i, j, k);
      const n = DIRS[d], nn = P(n[0], n[1], n[2]);
      for (let r = 0; r < 4; r++) {
        pos.set(v[r], 12 * q + 3 * r); nor.set(nn, 12 * q + 3 * r);
        vecinosPunto(...v.g[r], zc, nb, 8 * (4 * q + r), null);
      }
      ind.set([4 * q, 4 * q + 1, 4 * q + 2, 4 * q, 4 * q + 2, 4 * q + 3], 6 * q);
      cel[q] = idx(i, j, k);
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.BufferAttribute(pos, 3));
    g.setAttribute('normal', new THREE.BufferAttribute(nor, 3));
    g.setAttribute('uv', new THREE.BufferAttribute(uv, 2));
    g.setIndex(new THREE.BufferAttribute(ind, 1));
    const mat = new THREE.MeshLambertMaterial({
      map: S.tex, side: THREE.DoubleSide, clippingPlanes: S.clip,
      transparent: zi.transparente, opacity: zi.transparente ? 0.35 : 1, depthWrite: !zi.transparente,
      polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 1,
    });
    const m = new THREE.Mesh(g, mat);
    m.userData = { zona: zi, cel, nb };
    S.mallas[zi.nombre] = m;
    scene.add(m);
  });
}

function colorear() {
  for (const m of Object.values(S.mallas)) {
    pintar(m.geometry.attributes.uv.array, m.userData.cel, m.userData.nb);
    m.geometry.attributes.uv.needsUpdate = true;
  }
  for (const eje of 'xyz') if (S.cortes[eje]?.activo) construirCorte(eje);
  construirTrm();
}

// ---------------------------------------------------------------- T radiante media (mapa)
const TrmVal = (j, i, f = S.frame) => { const b = S.Trm[(f * S.ny + j) * S.nx + i]; return b ? S.meta.T0 + S.meta.dT * b : NaN; };
function construirTrm() {
  if (S.trmMesh) { scene.remove(S.trmMesh); S.trmMesh.geometry.dispose(); S.trmMesh = null; }
  if (!S.Trm || !$('trmOn').checked) return;
  const { x, y } = S.meta, { nx, ny } = S, z = S.meta.trm.z;
  const lo = +$('tmin').value, hi = +$('tmax').value;
  // valor en vertices: promedio de las celdas validas que lo comparten
  const vv = new Float32Array((nx + 1) * (ny + 1));
  for (let J = 0; J <= ny; J++) for (let I = 0; I <= nx; I++) {
    let s = 0, n = 0;
    for (const [j, i] of [[J - 1, I - 1], [J - 1, I], [J, I - 1], [J, I]]) {
      if (j < 0 || i < 0 || j >= ny || i >= nx) continue;
      const v = TrmVal(j, i); if (!isNaN(v)) { s += v; n++; }
    }
    vv[J * (nx + 1) + I] = n ? s / n : NaN;
  }
  const pos = [], uv = [], ind = [], cel = [];
  for (let j = 0; j < ny; j++) for (let i = 0; i < nx; i++) {
    if (isNaN(TrmVal(j, i))) continue;
    const b = pos.length / 3;
    for (const [dj, di] of [[0, 0], [0, 1], [1, 1], [1, 0]]) {
      pos.push(...P(x[i + di], y[j + dj], z));
      uv.push((vv[(j + dj) * (nx + 1) + i + di] - lo) / (hi - lo), 0.5);
    }
    ind.push(b, b + 1, b + 2, b, b + 2, b + 3);
    cel.push(j * nx + i);
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  g.setAttribute('uv', new THREE.Float32BufferAttribute(uv, 2));
  g.setIndex(ind);
  S.trmMesh = new THREE.Mesh(g, new THREE.MeshBasicMaterial({ map: S.tex, side: THREE.DoubleSide }));
  S.trmMesh.userData = { trm: true, cel };
  scene.add(S.trmMesh);
}
function ocultarTechos() {
  const solo = $('trmSolo').checked;
  for (const zi of S.meta.zonas) {
    if (!zi.solido || !/^(cubierta|losa|lucernarios|alero)/.test(zi.nombre)) continue;
    const chk = [...$('capas').querySelectorAll('label')].find((l) => l.dataset.zona === zi.nombre)?.querySelector('input');
    if (chk) { chk.checked = !solo; chk.onchange(); }
  }
}

// ---------------------------------------------------------------- planos de corte
function construirCorte(eje) {
  const C = S.cortes[eje];
  if (C.mesh) { scene.remove(C.mesh); C.mesh.geometry.dispose(); C.mesh = null; }
  if (!C.activo) return;
  const { x, y, z } = S.meta, { nx, ny, nz } = S;
  const n = C.indice;
  let nu, nv, U, V, pt, cell;
  if (eje === 'x') { nu = ny; nv = nz; U = y; V = z; const c = 0.5 * (x[n] + x[n + 1]); pt = (u, v) => P(c, u, v); cell = (a, b) => idx(n, a, b); }
  if (eje === 'y') { nu = nx; nv = nz; U = x; V = z; const c = 0.5 * (y[n] + y[n + 1]); pt = (u, v) => P(u, c, v); cell = (a, b) => idx(a, n, b); }
  if (eje === 'z') { nu = nx; nv = ny; U = x; V = y; const c = 0.5 * (z[n] + z[n + 1]); pt = (u, v) => P(u, v, c); cell = (a, b) => idx(a, b, n); }
  const conAire = $('aireCortes').checked;
  const lista = [];
  for (let b = 0; b < nv; b++) for (let a = 0; a < nu; a++) {
    const c = cell(a, b);
    if (conAire || S.meta.zonas[S.zon[c]].solido) lista.push(a, b, c);
  }
  const nq = lista.length / 3;
  const pos = new Float32Array(nq * 12), uv = new Float32Array(nq * 8), cel = new Uint32Array(nq), ind = new Uint32Array(nq * 6);
  const nb = new Uint32Array(nq * 32).fill(SIN);
  const esq = [[0, 0], [1, 0], [1, 1], [0, 1]];
  // punto de grilla (I,J,K) de la esquina (a+du, b+dv) del corte
  const gp = eje === 'x' ? (A, B) => [n, A, B] : eje === 'y' ? (A, B) => [A, n, B] : (A, B) => [A, B, n];
  for (let q = 0; q < nq; q++) {
    const a = lista[3 * q], b = lista[3 * q + 1], c = lista[3 * q + 2];
    const vs = [pt(U[a], V[b]), pt(U[a + 1], V[b]), pt(U[a + 1], V[b + 1]), pt(U[a], V[b + 1])];
    for (let r = 0; r < 4; r++) {
      pos.set(vs[r], 12 * q + 3 * r);
      vecinosPunto(...gp(a + esq[r][0], b + esq[r][1]), S.zon[c], nb, 8 * (4 * q + r), eje);
    }
    ind.set([4 * q, 4 * q + 1, 4 * q + 2, 4 * q, 4 * q + 2, 4 * q + 3], 6 * q);
    cel[q] = c;
  }
  pintar(uv, cel, nb);
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.BufferAttribute(pos, 3));
  g.setAttribute('uv', new THREE.BufferAttribute(uv, 2));
  g.setIndex(new THREE.BufferAttribute(ind, 1));
  C.mesh = new THREE.Mesh(g, new THREE.MeshBasicMaterial({ map: S.tex, side: THREE.DoubleSide }));
  C.mesh.userData = { corte: eje, cel };
  scene.add(C.mesh);
}

function actualizarClip() {
  S.clip.length = 0;
  if ($('recortar').checked) {
    for (const eje of 'xyz') {
      const C = S.cortes[eje];
      if (!C?.activo) continue;
      const { x, y, z } = S.meta, n = C.indice;
      // se conserva el lado "de abajo" (z), Oeste (x) o Sur (y) del plano
      if (eje === 'z') S.clip.push(new THREE.Plane(new THREE.Vector3(0, -1, 0), 0.5 * (z[n] + z[n + 1])));
      if (eje === 'x') S.clip.push(new THREE.Plane(new THREE.Vector3(-1, 0, 0), 0.5 * (x[n] + x[n + 1])));
      if (eje === 'y') S.clip.push(new THREE.Plane(new THREE.Vector3(0, 0, 1), 0.5 * (y[n] + y[n + 1])));
    }
  }
  for (const m of Object.values(S.mallas)) { m.material.clippingPlanes = S.clip; m.material.needsUpdate = true; }
}

function uiCortes() {
  const cont = $('cortes'); cont.innerHTML = '';
  const { x, y, z } = S.meta;
  const ejes = { x: [x, 'X (O–E)'], y: [y, 'Y (S–N)'], z: [z, 'Z (altura)'] };
  const ini = { x: 0.5, y: 0.5, z: null };
  for (const [eje, [g, nom]] of Object.entries(ejes)) {
    const n = g.length - 1;
    let i0 = Math.floor(n * (ini[eje] ?? 0.5));
    if (eje === 'z') i0 = g.findIndex((v) => v >= 1.5) - 1;   // h = 1.5 m
    S.cortes[eje] = { activo: eje === 'z', indice: Math.max(0, i0), mesh: null };
    const row = document.createElement('div'); row.className = 'corte';
    row.innerHTML = `<label class="chk"><input type="checkbox" ${eje === 'z' ? 'checked' : ''}> ${nom}</label>
      <input type="range" min="0" max="${n - 1}" value="${S.cortes[eje].indice}"><span></span>`;
    const [chk, rng, val] = [row.querySelector('input[type=checkbox]'), row.querySelector('input[type=range]'), row.querySelector('span')];
    const upd = () => {
      const C = S.cortes[eje]; C.activo = chk.checked; C.indice = +rng.value;
      val.textContent = (0.5 * (g[C.indice] + g[C.indice + 1])).toFixed(2) + ' m';
      construirCorte(eje); actualizarClip(); pedirRender();
    };
    chk.onchange = upd; rng.oninput = upd;
    cont.append(row); upd();
  }
}

// ---------------------------------------------------------------- capas
function uiCapas() {
  const cont = $('capas'); cont.innerHTML = '';
  for (const zi of S.meta.zonas) {
    if (!zi.solido) continue;
    const row = document.createElement('label'); row.className = 'chk'; row.dataset.zona = zi.nombre;
    row.innerHTML = `<input type="checkbox" checked> ${NOMBRES[zi.nombre] || zi.nombre}
      <small title="absortancia solar / emisividad IR">α ${zi.alfa} · ε ${zi.eps}</small>`;
    const chk = row.querySelector('input');
    chk.onchange = () => { S.mallas[zi.nombre].visible = chk.checked; pedirRender(); };
    S.mallas[zi.nombre].visible = chk.checked;
    cont.append(row);
  }
  $('todas').onclick = () => cont.querySelectorAll('input').forEach((c) => { c.checked = true; c.onchange(); });
  $('ninguna').onclick = () => cont.querySelectorAll('input').forEach((c) => { c.checked = false; c.onchange(); });
}

// ---------------------------------------------------------------- sol
function posSol(hora) {
  const m = S.meta, rad = Math.PI / 180;
  const n = m.dia, lat = m.latitud * rad;
  const dec = 23.45 * rad * Math.sin(2 * Math.PI * (284 + n) / 365);
  const B = 2 * Math.PI * (n - 81) / 364;
  const eot = 9.87 * Math.sin(2 * B) - 7.53 * Math.cos(B) - 1.5 * Math.sin(B);
  const ts = hora + (4 * (m.longitud - m.meridiano) + eot) / 60;
  const H = 15 * (ts - 12) * rad;
  const E = -Math.cos(dec) * Math.sin(H);
  const N = Math.cos(lat) * Math.sin(dec) - Math.sin(lat) * Math.cos(dec) * Math.cos(H);
  const U = Math.sin(lat) * Math.sin(dec) + Math.cos(lat) * Math.cos(dec) * Math.cos(H);
  const alt = Math.asin(U) / rad;
  let az = Math.atan2(E, N) / rad; if (az < 0) az += 360;
  return { E, N, U, alt, az };
}
function actualizarSol(hora) {
  const s = posSol(hora);
  sunGroup.clear();
  const { x, y } = S.meta;
  const cx = 0.5 * (x[0] + x[x.length - 1]), cy = 0.5 * (y[0] + y[y.length - 1]);
  const R = 0.75 * Math.max(x[x.length - 1] - x[0], y[y.length - 1] - y[0]);
  const c = new THREE.Vector3(...P(cx, cy, 0));
  const d = new THREE.Vector3(...P(s.E, s.N, s.U)).normalize();
  if (s.alt > 0) {
    const p = c.clone().addScaledVector(d, R);
    const esf = new THREE.Mesh(new THREE.SphereGeometry(R * 0.035, 20, 12), new THREE.MeshBasicMaterial({ color: 0xf2a600 }));
    esf.position.copy(p); sunGroup.add(esf);
    sunGroup.add(new THREE.ArrowHelper(d.clone().negate(), p, R * 0.55, 0xf2a600, R * 0.06, R * 0.03));
    sunLight.position.copy(p); sunLight.intensity = 0.35;
  } else { sunLight.intensity = 0.0; }
  $('solTxt').textContent = s.alt > 0
    ? `Sol: altura ${s.alt.toFixed(1)}°, azimut ${s.az.toFixed(0)}° (desde el Norte) · día ${S.meta.dia}`
    : `Sol bajo el horizonte · día ${S.meta.dia}`;
}

// ---------------------------------------------------------------- sondas y grafico
function celdaDe(px, py, pz) {
  const f = (g, v) => { for (let i = 0; i < g.length - 1; i++) if (v >= g[i] && v < g[i + 1]) return i; return -1; };
  const i = f(S.meta.x, px), j = f(S.meta.y, py), k = f(S.meta.z, pz);
  return i < 0 || j < 0 || k < 0 ? -1 : idx(i, j, k);
}
function uiSondas() {
  const cont = $('sondas'); cont.innerHTML = '';
  S.sondas = S.meta.sondas.filter((s) => s.serie && s.serie.length);
  const ext = S.sondas.findIndex((s) => s.nombre === 'exterior');
  S.sondasSel = new Set([ext, ...S.sondas.map((_, i) => i).filter((i) => i !== ext).slice(0, 3)].filter((i) => i >= 0));
  S.sondas.forEach((s, i) => {
    const row = document.createElement('label'); row.className = 'chk';
    row.innerHTML = `<input type="checkbox" ${S.sondasSel.has(i) ? 'checked' : ''}> ${s.nombre}`;
    row.querySelector('input').onchange = (e) => {
      if (e.target.checked) { if (S.sondasSel.size >= 8) { e.target.checked = false; return; } S.sondasSel.add(i); }
      else S.sondasSel.delete(i);
      grafico();
    };
    cont.append(row);
  });
  grafico();
}
function valorEn(serie, h) {         // interpolacion lineal en la curva
  for (let i = 1; i < serie.length; i++) if (serie[i][0] >= h) {
    const [h0, t0] = serie[i - 1], [h1, t1] = serie[i];
    return t0 + (t1 - t0) * (h - h0) / (h1 - h0 || 1);
  }
  return serie[serie.length - 1][1];
}
function grafico() {
  $('sondas').hidden = S.graf !== 'sondas';
  if (S.graf === 'flujos') return graficoFlujos();
  const svg = $('svg'), W = 420, H = 190, ml = 34, mr = 8, mt = 8, mb = 22;
  const hAct = S.meta.horas[S.frame];
  const sel = [...S.sondasSel].sort((a, b) => a - b);
  const series = sel.map((i) => ({ i, s: S.sondas[i] }));
  const all = series.flatMap((se) => se.s.serie.map((p) => p[1]));
  let lo = Math.floor(Math.min(...all) - 1), hi = Math.ceil(Math.max(...all) + 1);
  if (!isFinite(lo)) { lo = 20; hi = 40; }
  const X = (h) => ml + (W - ml - mr) * h / 24, Y = (t) => mt + (H - mt - mb) * (1 - (t - lo) / (hi - lo));
  let g = '';
  const paso = hi - lo > 20 ? 5 : 2;
  for (let t = Math.ceil(lo / paso) * paso; t <= hi; t += paso)
    g += `<line x1="${ml}" x2="${W - mr}" y1="${Y(t)}" y2="${Y(t)}" stroke="#ececec"/><text x="${ml - 4}" y="${Y(t) + 3}" font-size="9" text-anchor="end" fill="#666">${t}</text>`;
  for (let h = 0; h <= 24; h += 3) g += `<text x="${X(h)}" y="${H - 6}" font-size="9" text-anchor="middle" fill="#666">${h}h</text>`;
  // horarios disponibles en 3D
  for (const h of S.meta.horas) g += `<line x1="${X(h)}" x2="${X(h)}" y1="${mt}" y2="${H - mb}" stroke="#d6d6d6" stroke-width="1"/>`;
  g += `<line x1="${X(hAct)}" x2="${X(hAct)}" y1="${mt}" y2="${H - mb}" stroke="#191919" stroke-width="1" stroke-dasharray="3 3"/>`;
  let leyenda = '';
  for (const { i, s: so } of series) {
    const ext = so.nombre === 'exterior';
    const color = ext ? '#8c8c8c' : SERIES[i % 8];
    const d = so.serie.map(([h, t], k) => `${k ? 'L' : 'M'}${X(h).toFixed(1)},${Y(t).toFixed(1)}`).join('');
    const v = valorEn(so.serie, hAct);
    g += `<path d="${d}" fill="none" stroke="${color}" stroke-width="2" ${ext ? 'stroke-dasharray="5 3"' : ''}/>`;
    g += `<circle cx="${X(hAct)}" cy="${Y(v)}" r="4" fill="${color}" stroke="#fff" stroke-width="1.5"/>`;
    leyenda += `<span><i class="sw" style="background:${color}"></i> ${so.nombre}: <b>${v.toFixed(1)}</b></span> `;
  }
  g += `<rect id="hit" x="${ml}" y="${mt}" width="${W - ml - mr}" height="${H - mt - mb}" fill="transparent"/>`;
  svg.innerHTML = g;
  $('grafSel').innerHTML = '';
  const hit = svg.querySelector('#hit');
  hit.onmousemove = (e) => {
    const r = svg.getBoundingClientRect();
    const h = Math.max(0, Math.min(24, ((e.clientX - r.left) / r.width * W - ml) / (W - ml - mr) * 24));
    const hh = Math.floor(h), mm = Math.round((h - hh) * 60 / 30) * 30;
    $('grafSel').textContent = `${hh}:${String(mm % 60).padStart(2, '0')} h: `
      + series.map(({ s: so }) => `${so.nombre} ${valorEn(so.serie, h).toFixed(1)}°`).join(' · ');
  };
  hit.onmouseleave = () => { $('grafSel').textContent = ''; };
  svg.parentElement.querySelector('.leyenda')?.remove();
  svg.parentElement.querySelector('.nota')?.remove();
  svg.insertAdjacentHTML('afterend', `<div class="leyenda muted">${leyenda}</div>`);
}

const COLOR_FLUJO = {
  'Cubierta': '#ec4647', 'Techo (losa)': '#ec4647', 'Cerramientos': SERIES[0], 'Muros exteriores': SERIES[0],
  'Lucernarios': SERIES[4], 'Ventanas': SERIES[4], 'Portones': SERIES[5], 'Zócalo': SERIES[6], 'Platea (piso)': '#8c6d4f', 'Piso': '#8c6d4f',
  'Máquinas': SERIES[2],
};
function graficoFlujos() {
  const svg = $('svg'), W = 420, H = 190, ml = 34, mr = 8, mt = 8, mb = 22;
  const F = S.meta.flujos;
  svg.parentElement.querySelector('.leyenda')?.remove();
  svg.parentElement.querySelector('.nota')?.remove();
  if (!F) { svg.innerHTML = '<text x="210" y="95" text-anchor="middle" font-size="11" fill="#666">sin datos de flujo para este caso</text>'; return; }
  const hAct = S.meta.horas[S.frame];
  // orden fijo: el sol y la cubierta primero; series casi nulas se omiten
  const nombres = Object.keys(F.series).filter((k) => Math.max(...F.series[k].map(Math.abs)) > 0.5)
    .sort((a, b) => Math.max(...F.series[b].map(Math.abs)) - Math.max(...F.series[a].map(Math.abs)));
  const all = nombres.flatMap((k) => F.series[k]);
  const lo = Math.min(0, Math.floor(Math.min(...all) / 5) * 5), hi = Math.ceil(Math.max(...all) / 5) * 5 || 5;
  const X = (h) => ml + (W - ml - mr) * h / 24, Y = (v) => mt + (H - mt - mb) * (1 - (v - lo) / (hi - lo));
  const paso = hi - lo > 60 ? 20 : hi - lo > 25 ? 10 : 5;
  let g = '';
  for (let v = Math.ceil(lo / paso) * paso; v <= hi; v += paso)
    g += `<line x1="${ml}" x2="${W - mr}" y1="${Y(v)}" y2="${Y(v)}" stroke="${v === 0 ? '#bdbdbd' : '#ececec'}"/><text x="${ml - 4}" y="${Y(v) + 3}" font-size="9" text-anchor="end" fill="#666">${v}</text>`;
  for (let h = 0; h <= 24; h += 3) g += `<text x="${X(h)}" y="${H - 6}" font-size="9" text-anchor="middle" fill="#666">${h}h</text>`;
  for (const h of S.meta.horas) g += `<line x1="${X(h)}" x2="${X(h)}" y1="${mt}" y2="${H - mb}" stroke="#d6d6d6"/>`;
  g += `<line x1="${X(hAct)}" x2="${X(hAct)}" y1="${mt}" y2="${H - mb}" stroke="#191919" stroke-dasharray="3 3"/>`;
  const serie = (k) => F.horas.map((h, i) => [h, F.series[k][i]]);
  let leyenda = '';
  for (const k of nombres) {
    const sol = k.startsWith('Sol');
    const color = sol ? '#f2a600' : (COLOR_FLUJO[k] || '#8c8c8c');
    const s = serie(k), v = valorEn(s, hAct);
    let kwh = 0; for (let i = 1; i < s.length; i++) kwh += 0.5 * (s[i][1] + s[i - 1][1]) * (s[i][0] - s[i - 1][0]);
    g += `<path d="${s.map(([h, q], i) => `${i ? 'L' : 'M'}${X(h).toFixed(1)},${Y(q).toFixed(1)}`).join('')}" fill="none" stroke="${color}" stroke-width="2" ${sol ? 'stroke-dasharray="5 3"' : ''}/>`;
    g += `<circle cx="${X(hAct)}" cy="${Y(v)}" r="4" fill="${color}" stroke="#fff" stroke-width="1.5"/>`;
    leyenda += `<span title="energía del día: ${kwh.toFixed(0)} kWh"><i class="sw" style="background:${color}"></i> ${k}: <b>${v.toFixed(1)}</b> kW · ${kwh.toFixed(0)} kWh/día</span>`;
  }
  g += `<rect id="hit" x="${ml}" y="${mt}" width="${W - ml - mr}" height="${H - mt - mb}" fill="transparent"/>`;
  svg.innerHTML = g;
  $('grafSel').textContent = '';
  const hit = svg.querySelector('#hit');
  hit.onmousemove = (e) => {
    const r = svg.getBoundingClientRect();
    const h = Math.max(0, Math.min(24, ((e.clientX - r.left) / r.width * W - ml) / (W - ml - mr) * 24));
    $('grafSel').textContent = `${Math.floor(h)}:${String(Math.round((h % 1) * 2) * 30 % 60).padStart(2, '0')} h: `
      + nombres.slice(0, 3).map((k) => `${k} ${valorEn(serie(k), h).toFixed(1)} kW`).join(' · ');
  };
  hit.onmouseleave = () => { $('grafSel').textContent = ''; };
  svg.insertAdjacentHTML('afterend', `<div class="leyenda muted">${leyenda}</div><div class="nota">Positivo: calor que cada elemento entrega al interior (convección + radiación de su cara interior). El sol que atraviesa vidrios y lucernarios se muestra aparte.</div>`);
}
function elegirGraf(cual) {
  S.graf = cual;
  $('tabSondas').classList.toggle('activo', cual === 'sondas');
  $('tabFlujos').classList.toggle('activo', cual === 'flujos');
  grafico();
}
$('tabSondas').onclick = () => elegirGraf('sondas');
$('tabFlujos').onclick = () => elegirGraf('flujos');
$('trmOn').onchange = () => { construirTrm(); pedirRender(); };
$('trmSolo').onchange = () => { ocultarTechos(); pedirRender(); };

// ---------------------------------------------------------------- tooltip
const ray = new THREE.Raycaster(), mouse = new THREE.Vector2();
let arrastrando = false, ultimoEv = null, tTimer = null;
renderer.domElement.addEventListener('pointerdown', () => { arrastrando = true; $('tooltip').hidden = true; });
window.addEventListener('pointerup', () => { arrastrando = false; });
renderer.domElement.addEventListener('pointerleave', () => { $('tooltip').hidden = true; });
renderer.domElement.addEventListener('pointermove', (e) => {
  if (arrastrando || e.buttons) { $('tooltip').hidden = true; return; }
  ultimoEv = e;
  clearTimeout(tTimer);
  tTimer = setTimeout(() => leerPunto(ultimoEv), 120);
});
function leerPunto(e) {
  const r = renderer.domElement.getBoundingClientRect();
  mouse.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
  ray.setFromCamera(mouse, camera);
  const objs = [...Object.values(S.mallas).filter((m) => m.visible), ...Object.values(S.cortes).map((c) => c.mesh).filter(Boolean), ...(S.trmMesh ? [S.trmMesh] : [])];
  const hits = ray.intersectObjects(objs, false).filter((h) =>
    !S.clip.length || h.object.userData.corte || S.clip.every((p) => p.distanceToPoint(h.point) >= 0));
  const tt = $('tooltip');
  if (!hits.length) { tt.hidden = true; return; }
  const h = hits[0], q = Math.floor(h.faceIndex / 2), c = h.object.userData.cel[q];
  if (h.object.userData.trm) {
    const j = Math.floor(c / S.nx), i = c % S.nx;
    tt.innerHTML = `<b>${TrmVal(j, i).toFixed(1)} °C</b> · temperatura radiante media<br><span class="muted">a ${S.meta.trm.z.toFixed(2)} m · x ${h.point.x.toFixed(2)} · y ${(-h.point.z).toFixed(2)} m</span>`;
    tt.hidden = false;
    tt.style.left = (e.clientX - r.left + 14) + 'px'; tt.style.top = (e.clientY - r.top + 14) + 'px';
    return;
  }
  const zi = S.meta.zonas[S.zon[c]];
  const T = Tcel(c);
  const p = h.point;
  let html = `<b>${T.toFixed(1)} °C</b> · ${NOMBRES[zi.nombre] || zi.nombre}${h.object.userData.corte ? ' (corte)' : ''}<br>`;
  if (zi.solido) html += `sistema: ${zi.sistema}<br>revestimiento: ${zi.revestimiento} (α ${zi.alfa}, ε ${zi.eps})<br>`;
  else html += 'aire<br>';
  html += `<span class="muted">x ${p.x.toFixed(2)} · y ${(-p.z).toFixed(2)} · z ${p.y.toFixed(2)} m</span>`;
  tt.innerHTML = html; tt.hidden = false;
  tt.style.left = (e.clientX - r.left + 14) + 'px'; tt.style.top = (e.clientY - r.top + 14) + 'px';
}

// ---------------------------------------------------------------- tiempo
function setFrame(f) {
  S.frame = f;
  const h = S.meta.horas[f];
  const nombres = { 9: 'mañana', 13: 'mediodía', 16: 'tarde', 19: 'tardecita' };
  $('horaTxt').textContent = `${String(h).padStart(2, '0')}:00 h${nombres[h] ? ' · ' + nombres[h] : ''}`;
  colorear(); actualizarSol(h); grafico(); pedirRender();
}
$('hora').oninput = (e) => setFrame(+e.target.value);
let timer = null;
$('play').onclick = () => {
  if (timer) { clearInterval(timer); timer = null; $('play').textContent = '▶'; return; }
  $('play').textContent = '❚❚';
  timer = setInterval(() => { const f = (S.frame + 1) % S.meta.horas.length; $('hora').value = f; setFrame(f); }, 1200);
};
$('suave').onchange = () => { colorear(); pedirRender(); };
$('aireCortes').onchange = () => { for (const e of 'xyz') construirCorte(e); pedirRender(); };
$('grafMin').onclick = () => { const c = $('grafCuerpo'); c.hidden = !c.hidden; $('grafMin').textContent = c.hidden ? '+' : '–'; };
$('recortar').onchange = () => { actualizarClip(); pedirRender(); };
for (const id of ['modo', 'tmin', 'tmax', 'tref']) $(id).onchange = () => { construirLUT(); colorear(); pedirRender(); };
$('autoRango').onclick = () => {            // rango de los solidos visibles en la hora actual
  let lo = 1e9, hi = -1e9;
  const vis = new Set(Object.values(S.mallas).filter((m) => m.visible).map((m) => m.userData.zona.nombre));
  for (let c = 0; c < S.N; c++) {
    const zi = S.meta.zonas[S.zon[c]];
    if (!vis.has(zi.nombre)) continue;
    const t = Tcel(c); if (t < lo) lo = t; if (t > hi) hi = t;
  }
  if (lo < hi) { $('tmin').value = Math.floor(lo); $('tmax').value = Math.ceil(hi); construirLUT(); colorear(); pedirRender(); }
};

// ---------------------------------------------------------------- carga
let cargaActual = 0;
async function cargar(id) {
  const yo = ++cargaActual;
  $('cargando').hidden = false;
  if (timer) $('play').click();
  await cargarScript(`data/${id}/datos.js`);
  if (yo !== cargaActual) return;          // se eligio otro caso mientras cargaba
  for (const C of Object.values(S.cortes)) if (C.mesh) { scene.remove(C.mesh); C.mesh.geometry.dispose(); }
  S.cortes = {};
  const D = window.SIMDATA[id];
  const meta = D.meta;
  S.meta = meta; S.zon = b64(D.zonas); S.T = b64(D.T); S.campoKey = null;
  S.Trm = D.Trm ? b64(D.Trm) : null;
  if (S.trmMesh) { scene.remove(S.trmMesh); S.trmMesh.geometry.dispose(); S.trmMesh = null; }
  $('secTrm').hidden = !S.Trm;
  delete window.SIMDATA[id];          // liberar el texto base64
  S.nx = meta.x.length - 1; S.ny = meta.y.length - 1; S.nz = meta.z.length - 1; S.N = S.nx * S.ny * S.nz;
  $('casoInfo').textContent = `${S.nx}×${S.ny}×${S.nz} celdas · ${meta.zonas.length - 1} regiones sólidas · `
    + `clima ${meta.clima.Tmax}/${meta.clima.Tmin} °C · último día simulado (régimen periódico)`;
  $('casoDesc').textContent = meta.descripcion || '';
  // rango de color: percentiles de los solidos
  let lo = 99, hi = -99;
  for (let f = 0; f < meta.horas.length; f++) for (let c = 0; c < S.N; c += 7) {
    if (!meta.zonas[S.zon[c]].solido) continue;
    const t = Tcel(c, f); if (t < lo) lo = t; if (t > hi) hi = t;
  }
  $('tmin').value = Math.floor(lo); $('tmax').value = Math.ceil(Math.min(hi, lo + 40));
  $('hora').max = meta.horas.length - 1;
  S.frame = Math.min(S.frame, meta.horas.length - 1);
  construirLUT();
  construirRegiones();
  uiCapas();
  uiCortes();
  uiSondas();
  // camara
  const [[bx0, bx1], [by0, by1]] = meta.bbox;
  const cx = 0.5 * (bx0 + bx1), cy = 0.5 * (by0 + by1), L = Math.max(bx1 - bx0, by1 - by0);
  controls.target.set(...P(cx, cy, 0.5));
  camera.position.set(...P(cx - 0.6 * L, cy - 1.15 * L, 1.0 * L));
  controls.update();
  const f0 = Math.min(+$('hora').value, meta.horas.length - 1);
  setFrame(f0);
  $('cargando').hidden = true;
  pedirRender();
}

function cargarScript(src) {
  return new Promise((ok, err) => {
    const sc = document.createElement('script');
    sc.src = src; sc.onload = () => { sc.remove(); ok(); };
    sc.onerror = () => err(new Error('no se pudo cargar ' + src));
    document.head.append(sc);
  });
}
function b64(txt) {
  const bin = atob(txt), u = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) u[i] = bin.charCodeAt(i);
  return u;
}

async function init() {
  resize();
  window.SIMDATA = window.SIMDATA || {};
  await cargarScript('data/casos.js');
  const casos = window.SIMCASOS;
  $('caso').innerHTML = casos.map((c) => `<option value="${c.id}">${c.titulo}</option>`).join('');
  $('caso').onchange = (e) => cargar(e.target.value);
  const q = new URLSearchParams(location.search).get('caso');
  if (q && casos.some((c) => c.id === q)) $('caso').value = q;
  await cargar($('caso').value);
  const prm = new URLSearchParams(location.search);       // enlaces directos a una vista
  if (prm.get('trm') === '1' && S.Trm) { $('trmOn').checked = $('trmSolo').checked = true; ocultarTechos(); construirTrm(); }
  if (prm.get('graf') === 'flujos') elegirGraf('flujos');
  if (prm.get('hora')) { const f = S.meta.horas.indexOf(+prm.get('hora')); if (f >= 0) { $('hora').value = f; setFrame(f); } }
  (function loop() {
    requestAnimationFrame(loop);
    controls.update();
    if (redibujar) { redibujar = false; renderer.render(scene, camera); }
  })();
}
window.__sim = { S, scene };   // acceso para depuracion desde la consola
init().catch((e) => { $('cargando').textContent = 'Error: ' + e.message; console.error(e); });
})();
