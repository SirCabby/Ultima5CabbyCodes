/* Ultima V map: the page (index.html).

   It draws every map of the game as the editor's Map page does (u5gui/page_map.py), from the data `make web` made
   from your copy of the game (data/u5-map.json, data/tiles.png), with the places' names on the surfaces, and shows
   on it what a save tells: where the party is, the things on each map, and everything there is to find, with what
   can still be had, what comes back later and what is gone. It only looks: nothing is ever written.

   A save comes from GameStateTracker (this page is a companion site: ?saveRootUrl= names the save's folder as the
   tracker serves it, and the SAVED.GAM there, or in its folders, is read with the SAVED.OOL beside it), from
   ?folderUrl= (a folder holding SAVED.GAM) or ?saveUrl= (SAVED.GAM itself), or from the files picked with Open
   save... or dropped on the page. What is shown is kept in the address after the # (the map, the square selected,
   the zoom), so a reload shows it again; the save's address stays as it came, so a reload reads the save again. */
(function () {
  'use strict';

  const U5 = window.U5;
  const {MapId, HERE, LATER, GONE} = U5;

  const DATA_URL = 'data/u5-map.json';
  const TILES_URL = 'data/tiles.png';
  const SMALL = 8;                      // pixels a square in the overview drawn for zooms below 16, as in the editor
  const ZOOMS = [[4, '25%'], [8, '50%'], [16, '100%'], [32, '200%'], [64, '400%']];
  const LEVELS = ZOOMS.map(([z]) => z);
  const DEFAULT_ZOOM = 16;
  const FIRST_ZOOM = {256: 16, 32: 32, 8: 64};     // each size of map starts at its own zoom
  const DRAG_DISTANCE = 10;             // a press moved this far (across and down added) is a drag, not a click
  const DOUBLE_CLICK_MS = 400;
  const NOTCH = 100;                    // the wheel's turn, in pixels, that zooms a step (touchpads add up to it)...
  const WHOLE_NOTCH = 40;               // ... and a single turn this big is a mouse wheel's notch: a step of its own
  const SKIP_FOLDERS = new Set(['u5editor-backups', 'u5-save-editor', '.git', '__pycache__']);
  const SCAN_DEPTH = 2;                 // how deep under the tracker's folder to look for SAVED.GAM
  const STATUS_WORDS = {[HERE]: '', [LATER]: 'not now', [GONE]: 'gone'};
  const THEME_KEY = 'u5map.theme';
  const TIP_DELAY = 450;
  const WAY_WITHIN = '#f2f2f2';         // the mark of a way to another floor of the same place (gold: out of it)

  const $ = id => document.getElementById(id);
  const ui = {
    saveChoice: $('save-choice'), saveName: $('save-name'), reload: $('reload-save'), open: $('open-save'),
    files: $('save-files'), themeBtn: $('theme-btn'),
    mapChoice: $('map-choice'), floorChoice: $('floor-choice'), zoomChoice: $('zoom-choice'),
    showParty: $('show-party'), showMarks: $('show-marks'), showLabels: $('show-labels'),
    notice: $('notice'), noticeText: $('notice-text'), noticeClose: $('notice-close'),
    area: $('map-area'), canvas: $('map-canvas'), zoomIn: $('zoom-in'), zoomOut: $('zoom-out'),
    message: $('map-message'), dropHint: $('drop-hint'), hover: $('hover-line'), dataNote: $('data-note'),
    partyText: $('party-text'), squareWhere: $('square-where'), squareStatus: $('square-status'),
    squareHere: $('square-here'),
    findFilter: $('find-filter'), findGroup: $('find-group'), findHere: $('find-here'), findGone: $('find-gone'),
    findList: $('find-list'), findCount: $('find-count'), findTotals: $('find-totals'),
    waysCard: $('ways-card'), wayList: $('way-list'), followWay: $('follow-way'),
    placesCard: $('places-card'), placeFilter: $('place-filter'), placeList: $('place-list'),
    lookInside: $('look-inside'),
    objectsCard: $('objects-card'), objectCount: $('object-count'), objectList: $('object-list'),
    tip: $('tip'),
  };

  const st = {
    game: null,
    saves: [],            // what can be shown: {key, label, save, from: 'tracker'|'url'|'files'|'base'}
    current: 0,
    save: null,           // the U5.Save shown
    source: null,         // where the saves came from, to read them again: {kind, url, name}
    opened: 0,            // how many saves were opened from this computer
    map: null,            // the MapId shown
    pic: null,            // its picture (U5.Save.picture)
    zoom: DEFAULT_ZOOM,
    zooms: Object.assign({}, FIRST_ZOOM),
    scroll: [0, 0],       // the map's pixel at the area's top left, where the map is bigger than the area
    size: [0, 0],         // the map area, in CSS pixels
    dpr: 1,
    selected: null,       // [x, y]
    hoverSquare: null,
    finds: [],            // every find, in the list's order
    at: new Map(),        // map key -> 'x,y' -> the finds there
    marks: new Map(),     // 'x,y' -> the finds there, on the map shown (none while Mark the finds is off)
    ways: new Map(),      // 'x,y' -> the ways from that square of the map shown
    arrivals: new Map(),  // 'x,y' -> the ways that bring the party onto that square of it
    goes: [],             // where the buttons of the square selected lead: [map, x, y]
    wayRows: [], wayEls: [], currentWay: null,      // the list of ways in and out: [kind, way]; the key of the one picked
    labelSpots: [], labelKey: '',   // where the places' names go on the map shown, at its zoom (Name the places)
    rows: [], rowEls: [], currentFind: null,
    places: [], placeEls: [], currentPlace: -1,
    things: [], thingEls: [], currentThing: -1,
    atlas: null, small: null, standIn: false,
    overview: null, overviewKey: '',
    colours: {},
    frame: 0, hashTimer: 0,
  };

  // -- small helpers ------------------------------------------------------------------------------------------
  function esc(text) {
    return String(text).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  }

  const cap = U5.capitalise;

  function plural(n, one, many) {
    return `${n} ${n === 1 ? one : (many || one + 's')}`;
  }

  function pad(n) {
    return String(n).padStart(2, '0');
  }

  function tileSpan(t, size) {
    const cols = st.game.c.ATLAS_COLUMNS;
    return `<span class="tile t${size}" style="background-position:-${(t % cols) * size}px -${Math.floor(t / cols) * size}px"></span>`;
  }

  function notice(html, error) {
    ui.noticeText.innerHTML = html || '';
    ui.notice.classList.toggle('is-error', Boolean(error));
    ui.notice.hidden = !html;
  }

  function mapMessage(html, error) {
    ui.message.innerHTML = html || '';
    ui.message.classList.toggle('is-error', Boolean(error));
    ui.message.hidden = !html;
  }

  /* Until the maps are read (and for good when they cannot be), the controls that work on them are off. */
  function controls(on) {
    for (const el of [ui.mapChoice, ui.floorChoice, ui.zoomChoice, ui.showParty, ui.showMarks, ui.showLabels,
                      ui.zoomIn, ui.zoomOut, ui.findFilter, ui.findGroup, ui.findHere, ui.findGone, ui.placeFilter,
                      ui.open]) {
      el.disabled = !on;
    }
  }

  // -- light or dark ---------------------------------------------------------------------------------------
  function readColours() {
    const cs = getComputedStyle(document.documentElement);
    for (const name of ['base', 'accent', 'later', 'dim', 'ok', 'danger', 'text']) {
      st.colours[name] = cs.getPropertyValue('--' + name).trim();
    }
  }

  function setUpTheme() {
    const media = window.matchMedia('(prefers-color-scheme: light)');
    const stored = () => {
      try {
        return window.localStorage.getItem(THEME_KEY);
      } catch (e) {
        return null;
      }
    };
    const apply = () => {
      const choice = stored();
      const light = choice ? choice === 'light' : media.matches;
      document.documentElement.setAttribute('data-theme', light ? 'light' : 'dark');
      ui.themeBtn.title = `Light or dark: now ${light ? 'light' : 'dark'}${choice ? '' : ', as the system has it'}. ` +
                          'Click for the other.';
      readColours();
      requestDraw();
    };
    media.addEventListener('change', () => {
      if (!stored()) apply();
    });
    ui.themeBtn.addEventListener('click', () => {
      const next = document.documentElement.getAttribute('data-theme') === 'light' ? 'dark' : 'light';
      try {
        if ((next === 'light') === media.matches) window.localStorage.removeItem(THEME_KEY);   // the system's again
        else window.localStorage.setItem(THEME_KEY, next);
      } catch (e) {
        document.documentElement.setAttribute('data-theme', next);
      }
      apply();
    });
    apply();
  }

  // -- the tiles' pictures ---------------------------------------------------------------------------------
  /* The tiles, from data/tiles.png; without it (the game had no TILES.16), stand-ins as the editor draws them: a
     colour for the ground, a letter for the rest. */
  async function loadAtlas() {
    const c = st.game.c, cols = c.ATLAS_COLUMNS, px = c.TILE_PX;
    const canvas = document.createElement('canvas');
    canvas.width = cols * px;
    canvas.height = Math.ceil(c.NUM_TILES / cols) * px;
    const ctx = canvas.getContext('2d', {willReadFrequently: true});
    let url = null;
    if (st.game.data.files.tiles) {
      try {
        const img = new Image();
        img.src = TILES_URL;
        await img.decode();
        ctx.drawImage(img, 0, 0);
        url = new URL(TILES_URL, document.baseURI).href;
      } catch (err) {
        url = null;
      }
    }
    if (!url) {
      standIn(ctx, cols, px);
      url = canvas.toDataURL();
      st.standIn = true;
    }
    st.small = smallTiles(ctx.getImageData(0, 0, canvas.width, canvas.height), cols, px);
    st.atlas = typeof createImageBitmap === 'function' ? await createImageBitmap(canvas) : canvas;
    document.documentElement.style.setProperty('--atlas', `url("${url}")`);
  }

  function standIn(ctx, cols, px) {
    const g = st.game, data = g.data;
    const rgb = c => `rgb(${c[0]}, ${c[1]}, ${c[2]})`;
    const people = new Set([...data.vehicleTiles, 0x112, 0x113, 0x114, 0x115, g.c.AVATAR_TILE]);
    ctx.font = 'bold 10px sans-serif';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    for (let t = 0; t < g.c.NUM_TILES; t++) {
      const ox = (t % cols) * px, oy = Math.floor(t / cols) * px;
      const colour = data.tileColours[String(t)];
      if (colour) {
        ctx.fillStyle = rgb(colour);
        ctx.fillRect(ox, oy, px, px);
        continue;
      }
      ctx.fillStyle = '#000';
      ctx.fillRect(ox, oy, px, px);
      const words = g.tileName(t).split(' ');
      const letter = ((words.length > 1 && ['A', 'An', 'The', 'On'].includes(words[0])) ? words[1] : words[0])
        .slice(0, 1).toUpperCase();
      if (t < 0x100) {
        ctx.fillStyle = rgb(data.palette[11]);
        ctx.fillText(letter, ox + px / 2, oy + px / 2 + 0.5);
        continue;
      }
      ctx.fillStyle = people.has(t) ? 'rgb(255, 255, 85)' : (t >= 0x140 ? 'rgb(255, 85, 85)' : rgb(data.palette[7]));
      ctx.strokeStyle = '#000';
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.arc(ox + px / 2, oy + px / 2, 6.5, 0, 2 * Math.PI);
      ctx.fill();
      ctx.stroke();
      ctx.fillStyle = '#000';
      ctx.fillText(t === g.c.AVATAR_TILE ? '@' : letter, ox + px / 2, oy + px / 2 + 0.5);
    }
  }

  /* Every tile at half size (each pixel the mean of four), for the overview: one 32-bit pixel each. */
  function smallTiles(image, cols, px) {
    const n = st.game.c.NUM_TILES, h = px / 2, src = image.data, w = image.width;
    const out = new Uint8ClampedArray(n * h * h * 4);
    for (let t = 0; t < n; t++) {
      const ox = (t % cols) * px, oy = Math.floor(t / cols) * px;
      for (let r = 0; r < h; r++) {
        for (let c = 0; c < h; c++) {
          const o = (t * h * h + r * h + c) * 4;
          const a = ((oy + 2 * r) * w + ox + 2 * c) * 4, b = a + w * 4;
          for (let k = 0; k < 4; k++) out[o + k] = (src[a + k] + src[a + 4 + k] + src[b + k] + src[b + 4 + k] + 2) >> 2;
        }
      }
    }
    return new Uint32Array(out.buffer);
  }

  function drawTile(ctx, t, x, y, w, h) {
    const cols = st.game.c.ATLAS_COLUMNS, px = st.game.c.TILE_PX;
    ctx.drawImage(st.atlas, (t % cols) * px, Math.floor(t / cols) * px, px, px, x, y, w, h);
  }

  /* What lies on a dungeon square: one tile, or two side by side. */
  function drawTops(ctx, x, y, w, h, tops) {
    const part = w / tops.length;
    tops.forEach((t, i) => drawTile(ctx, t, x + i * part, y, part, h));
  }

  /* The whole map at SMALL pixels a square, drawn once and scaled for the zooms below 16. */
  function overview() {
    const pic = st.pic, m = st.map;
    const key = st.game.isDungeon(m.location)
      ? `${m.key}|${Array.from(pic.tiles).join(',')}|${[...pic.tops].map(([k, v]) => k + ':' + v).join(';')}`
      : m.key;
    if (st.overview && st.overviewKey === key) return st.overview;
    const n = pic.size, s = SMALL, w = n * s, per = s * s, small = st.small;
    const canvas = document.createElement('canvas');
    canvas.width = canvas.height = w;
    const ctx = canvas.getContext('2d');
    const img = ctx.createImageData(w, w);
    const out = new Uint32Array(img.data.buffer);
    for (let y = 0; y < n; y++) {
      for (let x = 0; x < n; x++) {
        const base = pic.tiles[y * n + x] * per;
        for (let r = 0; r < s; r++) out.set(small.subarray(base + r * s, base + r * s + s), (y * s + r) * w + x * s);
      }
    }
    ctx.putImageData(img, 0, 0);
    ctx.imageSmoothingEnabled = true;
    for (const [k, tops] of pic.tops) {
      const [x, y] = k.split(',').map(Number);
      drawTops(ctx, x * s, y * s, s, s, tops);
    }
    st.overview = canvas;
    st.overviewKey = key;
    return canvas;
  }

  // -- drawing the map ---------------------------------------------------------------------------------------
  function requestDraw() {
    if (!st.frame) st.frame = window.requestAnimationFrame(draw);
  }

  function squares() {
    return st.game.mapSize(st.map);
  }

  /* Where the map's top left corner is in the area: a map smaller than the area is centred in it. */
  function origin() {
    const [w, h] = st.size, n = squares() * st.zoom;
    return [n <= w ? Math.round((w - n) / 2) : -st.scroll[0], n <= h ? Math.round((h - n) / 2) : -st.scroll[1]];
  }

  function clampScroll() {
    const [w, h] = st.size, n = squares() * st.zoom;
    st.scroll = [n <= w ? 0 : Math.max(0, Math.min(n - w, Math.round(st.scroll[0]))),
                 n <= h ? 0 : Math.max(0, Math.min(n - h, Math.round(st.scroll[1])))];
  }

  function roundRect(ctx, x, y, w, h, r) {
    ctx.beginPath();
    if (ctx.roundRect) ctx.roundRect(x, y, w, h, r);
    else ctx.rect(x, y, w, h);
  }

  function dot(ctx, cx, cy, r, fill) {
    ctx.beginPath();
    ctx.arc(cx, cy, r, 0, 2 * Math.PI);
    ctx.fillStyle = fill;
    ctx.fill();
    ctx.setLineDash([]);
    ctx.lineWidth = 1;
    ctx.strokeStyle = '#000';
    ctx.stroke();
  }

  /* A letter for what no tile shows: T a trap, S a secret door, R a room. */
  function badge(ctx, x, y, z, letter) {
    const c = st.colours, s = Math.max(9, z * 0.4);
    const rx = (x + 1) * z - s - 1, ry = (y + 1) * z - s - 1;
    roundRect(ctx, rx, ry, s, s, 2);
    ctx.fillStyle = letter === 'T' ? c.danger : c.accent;
    ctx.fill();
    ctx.setLineDash([]);
    ctx.lineWidth = 1;
    ctx.strokeStyle = '#000';
    ctx.stroke();
    ctx.fillStyle = '#000';
    ctx.font = `bold ${Math.max(7, Math.floor(s * 0.75))}px sans-serif`;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText(letter, rx + s / 2, ry + s / 2 + 0.5);
  }

  /* A mark on each square where something can be found: an outline and a dot (gold there to be had, blue back
     later, a dashed grey outline gone); a small green dot for what G)et takes from the map. */
  function drawMarks(ctx, z) {
    const c = st.colours;
    for (const [k, found] of st.marks) {
      const [x, y] = k.split(',').map(Number);
      const status = U5.squareStatus(found);
      const minor = found.every(f => f.source === 'map');
      const colour = minor ? c.ok : {[HERE]: c.accent, [LATER]: c.later, [GONE]: c.dim}[status];
      if (z < 16) {
        if (minor && z < 8) continue;
        dot(ctx, (x + 0.5) * z, (y + 0.5) * z, Math.max(2.5, z / 2.6), colour);
        continue;
      }
      if (!minor) {
        const lw = Math.max(1.5, z / 12), inset = lw / 2 + 0.5;
        ctx.lineWidth = lw;
        ctx.strokeStyle = colour;
        ctx.setLineDash(status === GONE ? [4 * lw, 2 * lw] : []);
        roundRect(ctx, x * z + inset, y * z + inset, z - 2 * inset, z - 2 * inset, z / 8);
        ctx.stroke();
      }
      if (status !== GONE) {
        const r = Math.max(2.5, z / (minor ? 10 : 7));
        dot(ctx, (x + 1) * z - r - 1.5, y * z + r + 1.5, r, colour);
      }
    }
    ctx.setLineDash([]);
  }

  /* The triangles of a way's mark in a box s across at left, top: one up, one down, or both, one above the other
     (page_map.way_glyph). */
  function wayGlyph(left, top, s, up, down) {
    const m = s * 0.2, l = left + m, r = left + s - m, cx = left + s / 2;
    if (up && down) {
      const mid = top + s / 2;
      return [[[cx, top + m * 0.7], [r, mid - 0.6], [l, mid - 0.6]],
              [[l, mid + 0.6], [r, mid + 0.6], [cx, top + s - m * 0.7]]];
    }
    if (up) return [[[cx, top + m], [r, top + s - m], [l, top + s - m]]];
    return [[[l, top + m], [r, top + m], [cx, top + s - m]]];
  }

  /* A mark in the top left corner of each square a way up or down leads from: a triangle up, down or both, gold
     where it leads out of the place (or to the other surface), white where to another floor or level (a place's own
     tile says E)nter goes in); and a green one in the bottom left corner of each square E)nter or the falls bring the
     party in at. As the editor's maps. */
  function drawWays(ctx, z) {
    const c = st.colours, g = st.game, s = Math.max(9, z * 0.4);
    const box = (x, y, fill) => {
      roundRect(ctx, x, y, s, s, 2);
      ctx.fillStyle = fill;
      ctx.fill();
      ctx.setLineDash([]);
      ctx.lineWidth = 1;
      ctx.strokeStyle = '#000';
      ctx.stroke();
      ctx.fillStyle = '#000';
    };
    for (const [k, found] of st.ways) {
      const rises = new Set(found.map(w => w.rise));
      if (!rises.has(1) && !rises.has(-1)) continue;
      const [x, y] = k.split(',').map(Number), left = x * z + 1, top = y * z + 1;
      box(left, top, found.some(w => g.leaves(w)) ? c.accent : WAY_WITHIN);
      for (const points of wayGlyph(left, top, s, rises.has(1), rises.has(-1))) {
        ctx.beginPath();
        points.forEach(([px, py], i) => (i ? ctx.lineTo(px, py) : ctx.moveTo(px, py)));
        ctx.closePath();
        ctx.fill();
      }
    }
    for (const k of st.arrivals.keys()) {
      const [x, y] = k.split(',').map(Number), left = x * z + 1, top = (y + 1) * z - s - 1;
      box(left, top, c.ok);
      ctx.beginPath();
      ctx.arc(left + s / 2, top + s / 2, s * 0.22, 0, 2 * Math.PI);
      ctx.fill();
    }
  }

  let pageFont = '';

  /* The places' names are written in the page's own font (the editor's). */
  function labelFont(px) {
    if (!pageFont) pageFont = getComputedStyle(document.body).fontFamily;
    return `bold ${px}px ${pageFont}`;
  }

  /* Where the places' names go on the map shown (none while Name the places is off, nor on a place's map): laid
     out once for each map and zoom, as the editor lays them out (U5.labelLayout). */
  function labelSpots() {
    const m = st.map, z = st.zoom;
    if (!ui.showLabels.checked || !st.game.isSurface(m)) return [];
    const key = `${m.key}|${z}`;
    if (st.labelKey !== key) {
      const ctx = ui.canvas.getContext('2d');
      st.labelSpots = st.game.labelLayout(m.z, z, (text, px) => {
        ctx.font = labelFont(px);
        return ctx.measureText(text).width;
      });
      st.labelKey = key;
    }
    return st.labelSpots;
  }

  /* Each place's name beside it: white on a dark edge, which reads on any ground. ox, oy: the map's top left
     corner in the area, to leave out the names out of sight. */
  function drawLabels(ctx, z, ox, oy) {
    const spots = labelSpots();
    if (!spots.length) return;
    const px = st.game.labelPx(z), pad = U5.labelPad(px), D = st.dpr, [w, h] = st.size;
    ctx.font = labelFont(px);
    ctx.textAlign = 'left';
    ctx.textBaseline = 'alphabetic';
    ctx.lineJoin = 'round';
    ctx.lineWidth = 2 * pad;
    ctx.setLineDash([]);
    ctx.strokeStyle = 'rgba(0, 0, 0, 0.85)';
    ctx.fillStyle = '#ffffff';
    for (const s of spots) {
      if (ox + s.x > w || ox + s.x + s.w < 0 || oy + s.y > h || oy + s.y + s.h < 0) continue;
      // on whole device pixels, its capitals centred in the box
      const x = Math.round((s.x + pad) * D) / D, y = Math.round((s.y + s.h / 2 + 0.36 * px) * D) / D;
      ctx.strokeText(s.label.name, x, y);
      ctx.fillText(s.label.name, x, y);
    }
  }

  function draw() {
    st.frame = 0;
    const ctx = ui.canvas.getContext('2d');
    const D = st.dpr, [w, h] = st.size, c = st.colours;
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.fillStyle = c.base || '#17181c';
    ctx.fillRect(0, 0, ui.canvas.width, ui.canvas.height);
    if (!st.game || !st.map || !st.atlas) return;
    const g = st.game, pic = st.pic, m = st.map, z = st.zoom, n = squares();
    const [ox, oy] = origin();
    // the tiles, on whole device pixels: no seams between them at any scale
    const X = x => Math.round((ox + x * z) * D), Y = y => Math.round((oy + y * z) * D);
    if (pic) {
      if (z < 16) {
        ctx.imageSmoothingEnabled = z < SMALL;
        ctx.imageSmoothingQuality = 'high';
        ctx.drawImage(overview(), X(0), Y(0), X(n) - X(0), Y(n) - Y(0));
      } else {
        ctx.imageSmoothingEnabled = false;
        const x0 = Math.max(0, Math.floor(-ox / z)), y0 = Math.max(0, Math.floor(-oy / z));
        const x1 = Math.min(n - 1, Math.floor((w - ox) / z)), y1 = Math.min(n - 1, Math.floor((h - oy) / z));
        for (let y = y0; y <= y1; y++) {
          const top = Y(y), tall = Y(y + 1) - top;
          for (let x = x0; x <= x1; x++) drawTile(ctx, pic.tiles[y * n + x], X(x), top, X(x + 1) - X(x), tall);
        }
        for (const [k, tops] of pic.tops) {
          const [x, y] = k.split(',').map(Number);
          if (x >= x0 && x <= x1 && y >= y0 && y <= y1) drawTops(ctx, X(x), Y(y), X(x + 1) - X(x), Y(y + 1) - Y(y), tops);
        }
      }
    }
    // the rest in the map's own pixels (a square is z across), from its top left corner
    ctx.setTransform(D, 0, 0, D, Math.round(ox * D), Math.round(oy * D));
    if (pic && z >= 16) {
      for (const [k, letter] of pic.badges) {
        const [x, y] = k.split(',').map(Number);
        badge(ctx, x, y, z, letter);
      }
    }
    const s = st.save;
    if (!s) return;
    ctx.imageSmoothingEnabled = z < 16;
    for (const [x, y] of s.buriedStones(m)) drawTile(ctx, 0x119, x * z, y * z, z, z);
    for (const [x, y, t] of s.mapThings(m)) drawTile(ctx, t, x * z, y * z, z, z);
    drawMarks(ctx, z);
    if (z >= 16) drawWays(ctx, z);
    drawLabels(ctx, z, ox, oy);
    const sq = s.partyOn(m);
    if (sq) {
      const [px, py] = sq;
      const there = !g.isSurface(m) || s.outdoors;          // its own square, not the place it is in
      if (there) {
        const t = s.transport;
        drawTile(ctx, g.transportKind(t) !== null ? 0x100 + t : g.c.AVATAR_TILE, px * z, py * z, z, z);
      }
      const lw = Math.max(2, z / 6);
      ctx.lineWidth = lw;
      ctx.strokeStyle = c.accent;
      ctx.setLineDash(there ? [] : [4 * lw, 2 * lw]);
      ctx.beginPath();
      ctx.arc((px + 0.5) * z, (py + 0.5) * z, z * 1.1, 0, 2 * Math.PI);
      ctx.stroke();
    }
    if (st.selected) {
      const [sx, sy] = st.selected, lw = Math.max(1.5, z / 8);
      ctx.lineWidth = lw;
      ctx.setLineDash([]);
      ctx.strokeStyle = '#ffffff';
      ctx.strokeRect(sx * z - 1, sy * z - 1, z + 2, z + 2);
      ctx.setLineDash([4 * lw, 2 * lw]);
      ctx.strokeStyle = '#000000';
      ctx.strokeRect(sx * z - 1, sy * z - 1, z + 2, z + 2);
      ctx.setLineDash([]);
    }
  }

  function resize() {
    const w = ui.area.clientWidth, h = ui.area.clientHeight, D = window.devicePixelRatio || 1;
    if (w === st.size[0] && h === st.size[1] && D === st.dpr && ui.canvas.width) return;
    st.size = [w, h];
    st.dpr = D;
    ui.canvas.width = Math.max(1, Math.round(w * D));
    ui.canvas.height = Math.max(1, Math.round(h * D));
    if (st.map) clampScroll();
    draw();                               // at once: a canvas given a new size is blank until drawn again
  }

  // -- looking around: the view -------------------------------------------------------------------------
  function squareAt(px, py) {
    const [ox, oy] = origin(), z = st.zoom, n = squares();
    const x = Math.floor((px - ox) / z), y = Math.floor((py - oy) / z);
    return x >= 0 && x < n && y >= 0 && y < n ? [x, y] : null;
  }

  function centreOn(x, y) {
    const z = st.zoom, [w, h] = st.size;
    st.scroll = [(x + 0.5) * z - w / 2, (y + 0.5) * z - h / 2];
    clampScroll();
    requestDraw();
  }

  /* Scroll as little as needed to show square x, y. */
  function keepInView(x, y) {
    const z = st.zoom, [w, h] = st.size, [ox, oy] = origin();
    const left = ox + x * z, top = oy + y * z;
    if (left < 0) st.scroll[0] += left - z;
    else if (left + z > w) st.scroll[0] += left + 2 * z - w;
    if (top < 0) st.scroll[1] += top - z;
    else if (top + z > h) st.scroll[1] += top + 2 * z - h;
    clampScroll();
    requestDraw();
  }

  function showZoom() {
    ui.zoomChoice.value = String(st.zoom);
    ui.zoomIn.disabled = st.zoom === LEVELS[LEVELS.length - 1];
    ui.zoomOut.disabled = st.zoom === LEVELS[0];
  }

  /* Zoom, keeping the spot of the map at ``at`` (a point of the area; its middle by default) where it is. */
  function zoomTo(zoom, at) {
    const old = st.zoom;
    if (zoom === old || !st.map) return;
    const [w, h] = st.size;
    at = at || [w / 2, h / 2];
    const [ox, oy] = origin();
    const mx = (at[0] - ox) / old, my = (at[1] - oy) / old;          // in squares
    st.zoom = zoom;
    st.zooms[squares()] = zoom;
    st.scroll = [mx * zoom - at[0], my * zoom - at[1]];
    clampScroll();
    if (drag.press) {                                                  // the button is still down: drag on from here
      drag.press.at = at;
      drag.press.scroll = st.scroll.slice();
    }
    showZoom();
    requestDraw();
    writeHash();
  }

  function zoomStep(steps, at) {
    const i = Math.max(0, Math.min(LEVELS.length - 1, LEVELS.indexOf(st.zoom) + steps));
    zoomTo(LEVELS[i], at);
  }

  // -- which map ----------------------------------------------------------------------------------------
  function onSurface() {
    return st.game.isSurface(st.map);
  }

  /* The surface shown, or the one the place shown lies on. */
  function surfaceZ() {
    return onSurface() ? st.map.z : st.game.placeWorld(st.map.location);
  }

  function validMap(m) {
    const g = st.game;
    if (!m) return false;
    if (g.isSurface(m)) return m.z === g.c.BRITANNIA || m.z === g.c.UNDERWORLD;
    return g.floors(m.location).some(f => f.equals(m));
  }

  /* The list of maps: the two surfaces, then the places and dungeons under a heading for each kind (townes,
     villages, huts, castles, lighthouses, keeps, dungeons), as the editor's list has them (maps.map_groups). */
  function fillMapChoices() {
    const g = st.game;
    const group = (label, items) => {
      const og = document.createElement('optgroup');
      og.label = label;
      for (const [text, value] of items) og.append(new Option(text, value));
      return og;
    };
    ui.mapChoice.replaceChildren(
      group('Britannia and the Underworld', [['Britannia', 'b'], ['The Underworld', 'u']]),
      ...g.data.mapGroups.map(([heading, locs]) => group(heading, locs.map(loc => [g.locationName(loc), String(loc)]))));
  }

  /* The map and floor lists, as the map shown. */
  function showChoices() {
    const g = st.game, m = st.map;
    ui.mapChoice.value = g.isSurface(m) ? (m.z === g.c.BRITANNIA ? 'b' : 'u') : String(m.location);
    if (g.isSurface(m)) {
      ui.floorChoice.replaceChildren();
      ui.floorChoice.hidden = true;
    } else {
      const floors = g.locations.get(m.location).floors;
      ui.floorChoice.replaceChildren(...floors.map(([z, name]) => new Option(name, String(z))));
      ui.floorChoice.value = String(m.z);
      ui.floorChoice.hidden = floors.length < 2;
    }
    ui.placesCard.hidden = !g.isSurface(m);
    ui.objectsCard.hidden = !g.isSurface(m);
    ui.waysCard.hidden = g.isSurface(m);
    ui.showLabels.disabled = !g.isSurface(m);         // only the surfaces have places on them to name
  }

  /* The square to show first: the party's on this map; else, in a place or a dungeon, where E)nter brings the
     party in (a place's ground floor, a dungeon's first or last level); else the middle. */
  function home() {
    let sq = st.save ? st.save.partyOn(st.map) : null;
    if (!sq && st.arrivals.size && !onSurface()) sq = st.arrivals.keys().next().value.split(',').map(Number);
    const n = squares();
    return sq || [n >> 1, n >> 1];
  }

  /* Show map m: at the zoom each size of map was last seen at, its middle (or the party) selected. */
  function setMap(m, select = true) {
    const g = st.game, old = st.map;
    if (old && old.equals(m) && st.pic) return;
    if (old) st.zooms[g.mapSize(old)] = st.zoom;
    st.map = m;
    st.selected = null;
    st.hoverSquare = null;
    ui.hover.textContent = ' ';
    st.pic = st.save.picture(m);
    st.zoom = st.zooms[g.mapSize(m)] || DEFAULT_ZOOM;
    showZoom();
    showChoices();
    mark();
    clampScroll();
    if (select) {
      if (g.isSurface(m) && old && !g.isSurface(old) && m.z === g.placeWorld(old.location)) {
        selectSquare(...g.locations.get(old.location).square, true);          // back out of a place: its door
      } else {
        selectSquare(...home(), true);
      }
    }
    if (ui.findHere.checked) fillItems();
    fillPlaces();
    fillThings();
    fillWays();
    showMissing();
    requestDraw();
    writeHash();
  }

  /* Show map m (a surface, a floor of a place, a level of a dungeon) and select ``square`` on it. */
  function showMap(m, square) {
    setMap(m, !square);
    if (square) selectSquare(square[0], square[1], true);
  }

  /* A place picked in the list of maps: the party's floor or level if it is there, else the first (where E)nter
     from Britannia brings it in). */
  function openPlace(loc) {
    const party = st.save.partyMap();
    showMap(new MapId(loc, party.location === loc ? party.z : 0));
  }

  /* Look inside place loc from the surface shown: the party's floor or level if it is there, else where E)nter from
     this surface brings the party in (a dungeon's last level, from the Underworld). */
  function lookInside(loc) {
    const party = st.save.partyMap();
    if (party.location === loc) {
      showMap(party);
      return;
    }
    const [m, x, y] = st.game.entrance(loc, surfaceZ());
    showMap(m, [x, y]);
  }

  function showParty() {
    const s = st.save;
    if (s.started() && !s.partyOn(st.map)) {
      setMap(s.partyMap(), false);                    // show the party's map
      selectSquare(...home());
    }
    centreOn(...home());
    writeHash();
  }

  function showMissing() {
    if (st.pic) {
      mapMessage('');
      return;
    }
    const g = st.game, m = st.map;
    const name = g.isSurface(m) ? g.worldName(m.z) : g.mapName(m);
    mapMessage(`<h3>No map of ${esc(name)}</h3><p>The game's files for it were not found when this page's data was ` +
               'made. Run <code>make web</code> again with the game\'s folder (<code>GAME=…</code>).</p>');
  }

  // -- the save shown -------------------------------------------------------------------------------------
  function bySquare(finds) {
    const out = new Map();
    for (const f of finds) {
      const k = f.map.key;
      if (!out.has(k)) out.set(k, new Map());
      const squares_ = out.get(k), sq = `${f.x},${f.y}`;
      if (!squares_.has(sq)) squares_.set(sq, []);
      squares_.get(sq).push(f);
    }
    return out;
  }

  function findsAt(m, x, y) {
    const squares_ = st.at.get(m.key);
    return (squares_ && squares_.get(`${x},${y}`)) || [];
  }

  /* Ways by the square each leads from, or (arrivals) by the square each brings the party to: 'x,y' -> ways. */
  function waysBySquare(ways, arrivals) {
    const out = new Map();
    for (const w of ways) {
      const [x, y] = arrivals ? [w.tx, w.ty] : [w.x, w.y];
      if (x < 0) continue;
      const k = `${x},${y}`;
      if (!out.has(k)) out.set(k, []);
      out.get(k).push(w);
    }
    return out;
  }

  /* Mark what can be found on the map shown, and the ways from it and onto it. */
  function mark() {
    st.marks = ui.showMarks.checked ? (st.at.get(st.map.key) || new Map()) : new Map();
    st.ways = waysBySquare(st.save.ways(st.map), false);
    st.arrivals = waysBySquare(st.save.arrivals(st.map), true);
    requestDraw();
  }

  function refresh() {
    const s = st.save, g = st.game;
    st.pic = s.picture(st.map);
    st.finds = g.sortFinds(s.finds());
    st.at = bySquare(st.finds);
    mark();
    fillItems();
    fillPlaces();
    fillThings();
    fillWays();
    fillParty();
    describeSelection();
    showMissing();
    requestDraw();
  }

  function fillParty() {
    const s = st.save, g = st.game, entry = st.saves[st.current];
    if (!s.started()) {
      ui.partyText.innerHTML = '<p>No game has been started yet.</p>' + (entry && entry.from === 'base'
        ? '<p class="hint">This is the game as it begins (INIT.GAM). Open a save, or come here from ' +
          'GameStateTracker, to see where one stands.</p>' : '');
      return;
    }
    const [x, y] = s.position;
    const here = s.outdoors ? s.describeSquare(s.world, x, y) : '';
    let html = `<p><b>${esc(g.transportName(s.transport))}</b>, ${esc(s.where())}${here ? `<br>${esc(here)}` : ''}</p>`;
    html += `<p class="dim">Day ${s.get('day')} of month ${s.get('month')}, year ${s.get('year')}, at ` +
            `${pad(s.get('hour'))}:${pad(s.get('minute'))}.</p>`;
    const party = s.party();
    if (party.length) {
      html += '<table class="members"><thead><tr><th>In the party</th><th>Class</th><th class="num">Level</th>' +
              '<th class="num">Hit points</th><th>Status</th></tr></thead><tbody>';
      for (const r of party) {
        html += `<tr class="${r.statusName === 'Dead' ? 'down' : ''}"><td>${esc(r.name)}</td><td>${esc(r.className)}</td>` +
                `<td class="num">${r.level}</td><td class="num">${r.hp} / ${r.maxHp}</td><td>${esc(r.statusName)}</td></tr>`;
      }
      html += '</tbody></table>';
    }
    if (s.noOol && entry && entry.from !== 'base') {
      const other = s.outdoors ? g.worldName(s.world === g.c.BRITANNIA ? g.c.UNDERWORLD : g.c.BRITANNIA)
        : 'Britannia and the Underworld';
      html += `<p class="hint">No SAVED.OOL came with this save, so what is on ${esc(other)} (its ships, horses, ` +
              'creatures and what lies there) is not shown.</p>';
    }
    ui.partyText.innerHTML = html;
  }

  // -- the finds ------------------------------------------------------------------------------------------
  /* A find, as the selected square's card and the list's tip tell it. */
  function findText(f) {
    const g = st.game;
    const order = f.source === 'hidden' && f.order > 1 ? ` (the ${U5.ordinal(f.order)} thing S)earch turns up here)` : '';
    let state;
    if (f.status === HERE) state = '<span class="ok">✓ There to be had.</span>';
    else if (f.status === LATER) state = `<span class="later">↻ ${esc(f.state)}</span>`;
    else state = `<span class="dim">✗ ${esc(f.state)}</span>`;
    const note = f.note ? ` <span class="dim">${esc(f.note)}</span>` : '';
    let inside = '';
    const c = g.contents(f.contents);
    if (c && c.empty >= 1) {
      inside = `<br><b>Empty</b>: nothing can come out of it (${esc(c.what)}).`;
    } else if (c) {
      inside = `<br><b>Inside</b>, ${esc(c.when)} (${esc(c.what)}):<ul class="inside">` +
               c.lines.map(line => `<li>${esc(line)}</li>`).join('') + `</ul><span class="dim">${esc(c.emptyWords)}</span>`;
    }
    return `<b>${esc(cap(f.name))}</b>: ${esc(f.how)}${esc(order)}.${note}${inside}<br>${state}`;
  }

  /* Whether a piece of furniture S)earch looks in holds anything, or '' when it does: then the finds tell what. */
  function containerWords(name, found) {
    const theName = esc(U5.the(name).toLowerCase());
    if (!found.length) return `<b>Empty</b>: S)earch turns up nothing in ${theName}.`;
    if (found.some(f => f.status === HERE)) return '';
    if (found.some(f => f.status === LATER)) return `<b>Empty for now</b>: what ${theName} holds comes back, as told below.`;
    return `<b>Empty now</b>: everything in ${theName} has been found.`;
  }

  function isHere(f) {
    const m = st.map;
    return st.game.isSurface(m) ? f.map.equals(m) : f.map.location === m.location;
  }

  /* The list of finds, as the filters have it: sort by sort, each under a heading of its own, and a row for every
     find, each on its own square. */
  function fillItems() {
    const g = st.game;
    const text = ui.findFilter.value.trim().toLowerCase();
    const group = ui.findGroup.value;
    const here = ui.findHere.checked, noGone = ui.findGone.checked;
    const rows = st.finds.filter(f => {
      if (group && f.group !== group) return false;
      if (noGone && f.status === GONE) return false;
      if (here && !isHere(f)) return false;
      return !text || `${f.name} ${f.kind} ${g.mapName(f.map)} ${f.how} ${f.state}`.toLowerCase().includes(text);
    });
    const sortKey = f => `${f.group}\u0000${f.kind}`;
    const counts = new Map();
    for (const f of rows) counts.set(sortKey(f), (counts.get(sortKey(f)) || 0) + 1);
    const frag = document.createDocumentFragment();
    const els = [];
    let last = null;
    rows.forEach((f, n) => {
      if (sortKey(f) !== last) {
        last = sortKey(f);
        const head = document.createElement('div');
        head.className = 'find-head';
        head.textContent = `${f.kind} (${counts.get(last)})`;
        frag.append(head);
      }
      const word = STATUS_WORDS[f.status];
      const row = document.createElement('div');
      row.className = 'find-row' + (f.status === GONE ? ' gone' : '') + (f.key === st.currentFind ? ' current' : '');
      row.setAttribute('role', 'option');
      row.dataset.n = String(n);
      row.innerHTML = `${tileSpan(f.tile, 32)}<span class="text"><span class="name">${esc(cap(f.name))}` +
                      `${word ? ` <span class="word">(${word})</span>` : ''}</span>` +
                      `<span class="where">${esc(cap(g.mapName(f.map)))} · ${f.x}, ${f.y}</span></span>`;
      frag.append(row);
      els.push(row);
    });
    ui.findList.replaceChildren(frag);
    st.rows = rows;
    st.rowEls = els;
    const total = st.finds.length;
    ui.findCount.textContent = total ? `${rows.length} of ${total} shown.`
      : 'Nothing to show: the game\'s DATA.OVL and maps were not found when this page\'s data was made.';
    const counted = {[HERE]: 0, [LATER]: 0, [GONE]: 0};
    for (const f of st.finds) counted[f.status]++;
    ui.findTotals.innerHTML = total ? `In all: <span class="ok">${counted[HERE]} there to be had</span>, ` +
      `<span class="later">${counted[LATER]} back later</span>, ${counted[GONE]} gone.` : '';
  }

  function chooseFind(n) {
    const f = st.rows[n];
    if (!f) return;
    st.currentFind = f.key;
    st.rowEls.forEach((el, i) => el.classList.toggle('current', i === n));
    showMap(f.map, [f.x, f.y]);
    const k = st.rows.findIndex(r => r.key === f.key);     // the list is filled again for a new map when only its own
    if (k >= 0) st.rowEls[k].scrollIntoView({block: 'nearest'});
  }

  // -- places and things -------------------------------------------------------------------------------
  function fillPlaces() {
    if (!onSurface()) return;
    const old = st.places[st.currentPlace];
    const oldKey = old ? `${old.name}|${old.x}|${old.y}` : null;
    st.places = st.save.places(surfaceZ());
    st.currentPlace = -1;
    const frag = document.createDocumentFragment();
    st.placeEls = st.places.map((pl, i) => {
      const row = document.createElement('div');
      row.className = 'list-row';
      row.setAttribute('role', 'option');
      row.dataset.n = String(i);
      row.title = pl.note;
      row.innerHTML = `${tileSpan(pl.tile, 16)}<span class="label">${esc(pl.name)}<span class="dim">(${pl.x}, ${pl.y})</span></span>`;
      if (`${pl.name}|${pl.x}|${pl.y}` === oldKey) {
        st.currentPlace = i;
        row.classList.add('current');
      }
      frag.append(row);
      return row;
    });
    ui.placeList.replaceChildren(frag);
    filterPlaces();
    lookInsideEnabled();
  }

  function filterPlaces() {
    const text = ui.placeFilter.value.trim().toLowerCase();
    st.placeEls.forEach((row, i) => {
      const pl = st.places[i];
      row.hidden = Boolean(text) && !`${pl.name} (${pl.x}, ${pl.y}) ${pl.note}`.toLowerCase().includes(text);
    });
  }

  function lookInsideEnabled() {
    const pl = st.places[st.currentPlace];
    ui.lookInside.disabled = !(pl && pl.location >= 1 && pl.location <= st.game.c.DOOM);
  }

  function choosePlace(i) {
    const pl = st.places[i];
    if (!pl) return;
    st.currentPlace = i;
    st.placeEls.forEach((el, k) => el.classList.toggle('current', k === i));
    st.placeEls[i].scrollIntoView({block: 'nearest'});
    lookInsideEnabled();
    selectSquare(pl.x, pl.y, true);
  }

  function fillThings() {
    if (!onSurface()) return;
    const g = st.game, z = surfaceZ();
    const old = st.things[st.currentThing];
    st.things = st.save.things(z);
    st.currentThing = -1;
    const table = st.save.table(z).file;
    const frag = document.createDocumentFragment();
    st.thingEls = st.things.map((t, i) => {
      const row = document.createElement('div');
      row.className = 'list-row';
      row.setAttribute('role', 'option');
      row.dataset.n = String(i);
      row.title = `Slot ${t.slot} of ${table}'s object table.`;
      row.innerHTML = `${tileSpan(t.tile, 16)}<span class="label">${esc(g.tileName(t.tile))} at ${t.x}, ${t.y}</span>`;
      if (old && old.slot === t.slot) {
        st.currentThing = i;
        row.classList.add('current');
      }
      frag.append(row);
      return row;
    });
    ui.objectList.replaceChildren(frag);
    const creatures = st.things.filter(t => t.kind === 'creature').length;
    const vehicles = st.things.filter(t => t.kind === 'vehicle').length;
    const rest = st.things.length - creatures - vehicles;
    ui.objectCount.textContent = `${plural(creatures, 'creature')}, ${vehicles} to board (horses, carpets, ships, ` +
                                 `skiffs) and ${plural(rest, 'other thing')}, kept in ${table}.`;
  }

  function chooseThing(i) {
    const t = st.things[i];
    if (!t) return;
    st.currentThing = i;
    st.thingEls.forEach((el, k) => el.classList.toggle('current', k === i));
    st.thingEls[i].scrollIntoView({block: 'nearest'});
    selectSquare(t.x, t.y, true);
  }

  // -- the ways in and out ----------------------------------------------------------------------------
  /* Why a way is shut now, in a word or two for a list ('sealed', 'not yet', 'the party has no grapple'), or ''. */
  function wayShut(w) {
    return w.state ? w.state.split(':')[0].split('.')[0].toLowerCase() : '';
  }

  /* The ways into the place or dungeon shown and out of it (from any floor or level), and those between the floor or
     level shown and the others, each sort under a heading. */
  function fillWays() {
    if (onSurface()) return;
    const g = st.game, s = st.save, m = st.map, loc = m.location, name = g.locationName(loc);
    const sections = [['in', `Into ${name}`, s.waysIn(loc)], ['out', `Out of ${name}`, s.waysOut(loc)],
                      ['here', `${m.z < 0 && !g.isDungeon(loc) ? 'In' : 'On'} ${g.mapWords(m, loc)}`,
                       s.ways(m).filter(w => !g.leaves(w))]];
    const frag = document.createDocumentFragment();
    const rows = [], els = [];
    for (const [kind, heading, found] of sections) {
      if (!found.length) continue;
      const head = document.createElement('div');
      head.className = 'find-head';
      head.textContent = `${heading} (${found.length})`;
      frag.append(head);
      for (const w of found) {
        const [first, at, x, y] = kind === 'in' ? [g.arrivalText(w), w.to, w.tx, w.ty] : [g.wayText(w), w.map, w.x, w.y];
        const shut = wayShut(w), key = `${kind} ${w.map.location} ${w.map.z} ${w.x} ${w.y} ${w.how}`;
        const row = document.createElement('div');
        row.className = 'find-row' + (key === st.currentWay ? ' current' : '');
        row.setAttribute('role', 'option');
        row.dataset.n = String(rows.length);
        row.title = [w.need, w.state].filter(Boolean).join('\n');
        const second = x < 0 ? 'Any floor, off any edge' : `${g.floorName(loc, at.z)} · ${x}, ${y}`;
        row.innerHTML = `<span class="text"><span class="name">${esc(first)}` +
                        `${shut ? ` <span class="shut">(${esc(shut)})</span>` : ''}</span>` +
                        `<span class="where">${esc(second)}</span></span>`;
        frag.append(row);
        rows.push([kind, w, key]);
        els.push(row);
      }
    }
    ui.wayList.replaceChildren(frag);
    st.wayRows = rows;
    st.wayEls = els;
    ui.followWay.disabled = !rows.some(([, , key]) => key === st.currentWay);
  }

  /* A way picked in the list: its square (a way in: the square it brings the party to). */
  function chooseWay(n) {
    const row = st.wayRows[n];
    if (!row) return;
    const [kind, w, key] = row;
    st.currentWay = key;
    st.wayEls.forEach((el, i) => el.classList.toggle('current', i === n));
    st.wayEls[n].scrollIntoView({block: 'nearest'});
    ui.followWay.disabled = false;
    if (kind === 'in') showMap(w.to, [w.tx, w.ty]);
    else if (w.x >= 0) showMap(w.map, [w.x, w.y]);
  }

  /* Show where the way picked leads (a way in: where on the surface it is taken from). */
  function followWay() {
    const row = st.wayRows.find(([, , key]) => key === st.currentWay);
    if (!row) return;
    const [kind, w] = row;
    if (kind === 'in') showMap(w.map, [w.x, w.y]);
    else showMap(w.to, [w.tx, w.ty]);
  }

  /* A way on the square selected, with what it asks and why it is shut now, and a button that shows its other end. */
  function wayHtml(w, arrival) {
    const g = st.game;
    let head, text, there, go;
    if (arrival) {
      [head, text, there, go] = ['Way in', g.arrivalText(w), g.mapWords(w.map, w.to.location), [w.map, w.x, w.y]];
    } else {
      head = w.rise === 1 ? 'Way up' : w.rise === -1 ? 'Way down' : g.isSurface(w.map) ? 'Way in' : 'Way out';
      [text, there, go] = [g.wayText(w), g.mapWords(w.to, w.map.location), [w.to, w.tx, w.ty]];
    }
    st.goes.push(go);
    return `<div class="find"><b>${head}</b>: ${esc(text)}.` +
           (w.need ? `<br><span class="dim">${esc(w.need)}</span>` : '') +
           (w.state ? `<br><span class="bad">✗ ${esc(w.state)}</span>` : '') +
           `<div class="row"><button type="button" class="btn btn-link" data-go="${st.goes.length - 1}" ` +
           `title="Show ${esc(there)}, ${go[1]}, ${go[2]} selected.">Show ${esc(there)}</button></div></div>`;
  }

  // -- the square selected --------------------------------------------------------------------------------
  function selectSquare(x, y, centre = false) {
    const n = squares();
    st.selected = [Math.max(0, Math.min(n - 1, x)), Math.max(0, Math.min(n - 1, y))];
    if (centre) centreOn(...st.selected);
    if (st.save) describeSelection();
    requestDraw();
    writeHash();
  }

  function describeSelection() {
    if (!st.selected || !st.save) return;
    const g = st.game, s = st.save, m = st.map, [x, y] = st.selected;
    const desc = s.describeOn(m, x, y);
    const where = g.isSurface(m) ? '' : `${esc(g.mapName(m))} · `;
    ui.squareWhere.innerHTML = `${where}<b>${x}, ${y}</b>` + (desc ? ` · ${esc(desc)}` : '');
    const party = s.partyOn(m);
    let status = '';
    if (party && party[0] === x && party[1] === y) {
      status = !g.isSurface(m) || s.outdoors ? 'The party is here.' : `The party is in ${esc(g.locationName(s.location))}.`;
    }
    ui.squareStatus.innerHTML = status;
    const found = findsAt(m, x, y);
    const container = s.container(m, x, y);
    const words = container ? containerWords(container, found) : '';
    st.goes = [];
    const ways = (st.ways.get(`${x},${y}`) || []).map(w => wayHtml(w, false)).join('') +
                 (st.arrivals.get(`${x},${y}`) || []).map(w => wayHtml(w, true)).join('');
    ui.squareHere.innerHTML = ways + (words ? `<div class="find">${words}</div>` : '') +
                              found.map(f => `<div class="find">${findText(f)}</div>`).join('');
  }

  function hovered(x, y) {
    const s = st.save, m = st.map;
    if (!s) return;
    let desc = s.describeOn(m, x, y);
    const party = s.partyOn(m);
    if (party && party[0] === x && party[1] === y) desc = (desc ? desc + ', ' : '') + 'the party';
    for (const w of st.ways.get(`${x},${y}`) || []) desc = (desc ? desc + ' · ' : '') + st.game.wayText(w);
    for (const w of st.arrivals.get(`${x},${y}`) || []) desc = (desc ? desc + ' · ' : '') + st.game.arrivalText(w);
    const found = findsAt(m, x, y);
    if (found.length) {
      const names = found.slice(0, 3).map(f => f.name).join(', ') + (found.length > 3 ? ` and ${found.length - 3} more` : '');
      desc = (desc ? desc + ' · ' : '') + `to find: ${names}`;
    }
    if (s.container(m, x, y) && !found.some(f => f.status === HERE)) {
      desc += ' · empty' + (found.some(f => f.status === LATER) ? ' for now' : '');
    }
    ui.hover.textContent = `${x}, ${y}  ${desc}`;
  }

  /* A double-click on a square: on a surface, a place there is looked inside. */
  function activated(x, y) {
    selectSquare(x, y);
    if (!onSurface()) return;
    const place = st.save.placeAt(st.map.z, x, y);
    if (place && place.location >= 1 && place.location <= st.game.c.DOOM) lookInside(place.location);
  }

  // -- the mouse and the keys over the map ------------------------------------------------------------
  /* Anywhere over the map the wheel zooms around the pointer and dragging moves the map. A press let go without
     dragging is a click: it selects the square; a second press soon after a click (not after a drag) makes a
     double-click. As the editor's maps. */
  const drag = {press: null, dragging: false, clicked: false, last: {t: 0, x: 0, y: 0}, wheel: 0};

  function localPoint(e) {
    const r = ui.area.getBoundingClientRect();
    return [e.clientX - r.left, e.clientY - r.top];
  }

  function hovering(p) {
    const sq = squareAt(p[0], p[1]);
    if (sq && (!st.hoverSquare || sq[0] !== st.hoverSquare[0] || sq[1] !== st.hoverSquare[1])) {
      st.hoverSquare = sq;
      hovered(sq[0], sq[1]);
    }
  }

  function endDrag() {
    if (drag.dragging) {
      drag.dragging = false;
      ui.area.classList.remove('dragging');
    }
  }

  function setUpMouse() {
    const area = ui.area;
    area.addEventListener('pointerdown', e => {
      if (e.button !== 0 || !st.map || e.target.closest('.zoom-buttons')) return;
      const p = localPoint(e), now = performance.now(), last = drag.last;
      const second = now - last.t < DOUBLE_CLICK_MS && Math.abs(p[0] - last.x) + Math.abs(p[1] - last.y) < DRAG_DISTANCE;
      drag.last = {t: second ? 0 : now, x: p[0], y: p[1]};
      endDrag();
      drag.press = {at: p, scroll: st.scroll.slice(), double: second && drag.clicked};
      try {
        area.setPointerCapture(e.pointerId);
      } catch (err) {
        /* the pointer is gone already */
      }
      area.focus({preventScroll: true, focusVisible: false});
      e.preventDefault();
    });
    area.addEventListener('pointermove', e => {
      const p = localPoint(e);
      if (st.map) hovering(p);
      if (drag.press && !(e.buttons & 1)) {
        drag.press = null;                                 // let go somewhere the release never reached us
        endDrag();
      }
      if (!drag.press) return;
      const dx = p[0] - drag.press.at[0], dy = p[1] - drag.press.at[1];
      if (!drag.dragging && Math.abs(dx) + Math.abs(dy) >= DRAG_DISTANCE) {
        drag.dragging = true;
        area.classList.add('dragging');
      }
      if (drag.dragging) {                                 // the spot grabbed stays under the pointer
        st.scroll = [drag.press.scroll[0] - dx, drag.press.scroll[1] - dy];
        clampScroll();
        requestDraw();
      }
    });
    const release = e => {
      if (e.button !== 0 || !drag.press) return;
      const {at, double} = drag.press;
      drag.press = null;
      if (drag.dragging) {
        endDrag();
        drag.clicked = false;
        writeHash();
        return;
      }
      drag.clicked = !double;
      const sq = squareAt(at[0], at[1]);
      if (sq) (double ? activated : selectSquare)(sq[0], sq[1]);
    };
    area.addEventListener('pointerup', release);
    area.addEventListener('pointercancel', () => {
      drag.press = null;
      endDrag();
    });
    area.addEventListener('wheel', e => {
      if (!st.map) return;
      let d = e.deltaY;
      if (e.deltaMode === 1) d *= 40;
      else if (e.deltaMode === 2) d *= 800;
      if (!d) return;                                      // only sideways: leave it be
      e.preventDefault();
      let steps;
      if (Math.abs(d) >= WHOLE_NOTCH) {
        drag.wheel = 0;
        steps = d < 0 ? 1 : -1;
      } else {
        if ((d > 0) !== (drag.wheel > 0)) drag.wheel = 0;  // turned back the other way
        drag.wheel += d;
        steps = -Math.trunc(drag.wheel / NOTCH);
        drag.wheel += steps * NOTCH;
      }
      if (steps) {
        const p = localPoint(e);
        zoomStep(steps, p);
        hovering(p);
      }
    }, {passive: false});
    area.addEventListener('keydown', e => {
      if (!st.map || e.altKey || e.ctrlKey || e.metaKey) return;
      const moves = {ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1]};
      if (moves[e.key]) {
        const [x, y] = st.selected || home(), [dx, dy] = moves[e.key], step = e.shiftKey ? 8 : 1;
        selectSquare(x + dx * step, y + dy * step);
        keepInView(...st.selected);
      } else if (e.key === '+' || e.key === '=') {
        zoomStep(1);
      } else if (e.key === '-' || e.key === '_') {
        zoomStep(-1);
      } else if (e.key === 'Enter' && st.selected) {
        activated(...st.selected);
      } else {
        return;
      }
      e.preventDefault();
    });
    ui.zoomIn.addEventListener('click', () => zoomStep(1));
    ui.zoomOut.addEventListener('click', () => zoomStep(-1));
    new ResizeObserver(resize).observe(area);
    window.addEventListener('resize', resize);
  }

  // -- lists: picking with the mouse and the keys -----------------------------------------------------
  function listKeys(list, count, current, choose) {
    list.addEventListener('keydown', e => {
      const n = count();
      if (!n) return;
      const visible = i => !list.children.length || !(list.querySelector(`[data-n="${i}"]`) || {}).hidden;
      let i = current();
      const step = (from, by) => {
        let k = from;
        for (;;) {
          k += by;
          if (k < 0 || k >= n) return from;
          if (visible(k)) return k;
        }
      };
      switch (e.key) {
        case 'ArrowDown': i = i < 0 ? step(-1, 1) : step(i, 1); break;
        case 'ArrowUp': i = i < 0 ? step(n, -1) : step(i, -1); break;
        case 'Home': i = step(-1, 1); break;
        case 'End': i = step(n, -1); break;
        case 'PageDown': for (let k = 0; k < 10; k++) i = step(Math.max(i, -1), 1); break;
        case 'PageUp': for (let k = 0; k < 10; k++) i = step(i < 0 ? n : i, -1); break;
        default: return;
      }
      e.preventDefault();
      if (i >= 0 && i < n) choose(i);
    });
  }

  function setUpLists() {
    ui.findList.addEventListener('click', e => {
      const row = e.target.closest('.find-row');
      if (row) chooseFind(Number(row.dataset.n));
    });
    listKeys(ui.findList, () => st.rows.length,
             () => st.rows.findIndex(f => f.key === st.currentFind), chooseFind);
    ui.placeList.addEventListener('click', e => {
      const row = e.target.closest('.list-row');
      if (row) choosePlace(Number(row.dataset.n));
    });
    ui.placeList.addEventListener('dblclick', e => {
      const row = e.target.closest('.list-row');
      const pl = row && st.places[Number(row.dataset.n)];
      if (pl && pl.location >= 1 && pl.location <= st.game.c.DOOM) lookInside(pl.location);
    });
    listKeys(ui.placeList, () => st.places.length, () => st.currentPlace, choosePlace);
    ui.placeList.addEventListener('keydown', e => {
      if (e.key === 'Enter' && !ui.lookInside.disabled) ui.lookInside.click();
    });
    ui.objectList.addEventListener('click', e => {
      const row = e.target.closest('.list-row');
      if (row) chooseThing(Number(row.dataset.n));
    });
    listKeys(ui.objectList, () => st.things.length, () => st.currentThing, chooseThing);
    ui.lookInside.addEventListener('click', () => {
      const pl = st.places[st.currentPlace];
      if (pl && pl.location >= 1 && pl.location <= st.game.c.DOOM) lookInside(pl.location);
    });
    ui.squareHere.addEventListener('click', e => {
      const btn = e.target.closest('[data-go]');
      const go = btn && st.goes[Number(btn.dataset.go)];
      if (go) showMap(go[0], [go[1], go[2]]);
    });
    ui.wayList.addEventListener('click', e => {
      const row = e.target.closest('.find-row');
      if (row) chooseWay(Number(row.dataset.n));
    });
    ui.wayList.addEventListener('dblclick', e => {
      if (e.target.closest('.find-row')) followWay();
    });
    listKeys(ui.wayList, () => st.wayRows.length,
             () => st.wayRows.findIndex(([, , key]) => key === st.currentWay), chooseWay);
    ui.wayList.addEventListener('keydown', e => {
      if (e.key === 'Enter' && !ui.followWay.disabled) followWay();
    });
    ui.followWay.addEventListener('click', followWay);
    ui.findFilter.addEventListener('input', fillItems);
    ui.findGroup.addEventListener('change', fillItems);
    ui.findHere.addEventListener('change', fillItems);
    ui.findGone.addEventListener('change', fillItems);
    ui.placeFilter.addEventListener('input', filterPlaces);
    ui.showMarks.addEventListener('change', mark);
    ui.showLabels.addEventListener('change', requestDraw);
    ui.showParty.addEventListener('click', showParty);
    ui.mapChoice.addEventListener('change', () => {
      const g = st.game, v = ui.mapChoice.value;
      if (v === 'b' || v === 'u') {
        showMap(v === 'b' ? g.BRITANNIA_MAP : g.UNDERWORLD_MAP);
        return;
      }
      openPlace(Number(v));
    });
    ui.floorChoice.addEventListener('change', () => {
      const z = Number(ui.floorChoice.value);
      if (!onSurface() && z !== st.map.z) showMap(new MapId(st.map.location, z));
    });
    ui.zoomChoice.replaceChildren(...ZOOMS.map(([z, text]) => new Option(text, String(z))));
    ui.zoomChoice.addEventListener('change', () => zoomTo(Number(ui.zoomChoice.value)));
    setUpTip();
  }

  /* The tip over the list of finds: all the editor's tip tells (what is inside a chest, how often it is empty). */
  function setUpTip() {
    let timer = 0, over = null;
    const hide = () => {
      clearTimeout(timer);
      timer = 0;
      ui.tip.hidden = true;
    };
    const show = row => {
      const f = st.rows[Number(row.dataset.n)];
      if (!f || !row.isConnected) return;
      ui.tip.innerHTML = findText(f);
      ui.tip.hidden = false;
      const r = row.getBoundingClientRect(), t = ui.tip.getBoundingClientRect();
      let left = r.left - t.width - 10;
      if (left < 8) left = Math.max(8, Math.min(window.innerWidth - t.width - 8, r.left + 40));
      const below = left >= r.left;                      // no room beside the list: under the row instead
      let top = below ? r.bottom + 4 : r.top;
      if (top + t.height > window.innerHeight - 8) top = below ? r.top - t.height - 4 : window.innerHeight - t.height - 8;
      ui.tip.style.left = `${Math.round(left)}px`;
      ui.tip.style.top = `${Math.round(Math.max(8, top))}px`;
    };
    ui.findList.addEventListener('mousemove', e => {
      const row = e.target.closest('.find-row');
      if (row !== over) {
        hide();
        over = row;
      }
      if (row && ui.tip.hidden && !timer) {
        timer = setTimeout(() => {
          timer = 0;
          show(row);
        }, TIP_DELAY);
      }
    });
    ui.findList.addEventListener('mouseleave', () => {
      hide();
      over = null;
    });
    ui.findList.addEventListener('scroll', hide, {passive: true});
    ui.findList.addEventListener('pointerdown', hide);
    ui.findList.addEventListener('keydown', hide);
  }

  // -- what is shown, in the address -------------------------------------------------------------------
  function writeHash() {
    clearTimeout(st.hashTimer);
    st.hashTimer = setTimeout(() => {
      if (!st.map) return;
      const parts = [`map=${st.map.location},${st.map.z}`];
      if (st.selected) parts.push(`sel=${st.selected[0]},${st.selected[1]}`);
      parts.push(`zoom=${st.zoom}`);
      const entry = st.saves[st.current];
      if (entry && st.current !== firstSave()) parts.push(`save=${encodeURIComponent(entry.key)}`);
      const hash = '#' + parts.join('&');
      if (window.location.hash !== hash) {
        window.history.replaceState(window.history.state, '', window.location.pathname + window.location.search + hash);
      }
    }, 150);
  }

  function readHash() {
    const p = new URLSearchParams(window.location.hash.slice(1));
    const m = MapId.parse(p.get('map'));
    const sel = /^(\d+),(\d+)$/.exec(p.get('sel') || '');
    const zoom = Number(p.get('zoom'));
    return {map: validMap(m) ? m : null, sel: sel ? [Number(sel[1]), Number(sel[2])] : null,
            zoom: LEVELS.includes(zoom) ? zoom : null, save: p.get('save')};
  }

  function showView(view) {
    if (!view.map) return false;
    setMap(view.map, false);
    if (view.zoom) {
      st.zoom = view.zoom;
      st.zooms[squares()] = view.zoom;
      showZoom();
    }
    const [x, y] = view.sel || home();
    selectSquare(x, y, true);
    return true;
  }

  // -- the saves -------------------------------------------------------------------------------------------
  /* The save to show first: the first started one (a tracker's folder may hold the game folder's own SAVED.GAM,
     a game not yet begun, beside the real one). */
  function firstSave() {
    const i = st.saves.findIndex(e => e.from !== 'base' && e.save.started());
    if (i >= 0) return i;
    const j = st.saves.findIndex(e => e.from !== 'base');
    return j >= 0 ? j : 0;
  }

  function showSaveChoices() {
    const sel = ui.saveChoice;
    sel.replaceChildren(...st.saves.map((e, i) => new Option(e.label, String(i))));
    sel.value = String(st.current);
    sel.hidden = st.saves.length < 2;
    const entry = st.saves[st.current];
    ui.saveName.hidden = st.saves.length >= 2;
    ui.saveName.innerHTML = entry ? esc(entry.label) : 'No save open';
    ui.reload.hidden = !(entry && entry.from !== 'base' && entry.from !== 'files' && st.source);
  }

  function showSave(i, view, party = false) {
    const first = !st.save;
    st.current = i;
    st.save = st.saves[i].save;
    showSaveChoices();
    if (first) {
      if (view && view.map) {
        showView(view);
        refresh();
      } else {
        setMap(st.save.partyMap(), false);
        if (view && view.zoom) {
          st.zoom = view.zoom;
          st.zooms[squares()] = view.zoom;
          showZoom();
        }
        refresh();
        selectSquare(...home());
        showParty();
      }
    } else {
      refresh();
      if (party) {
        setMap(st.save.partyMap(), false);
        selectSquare(...home());
        showParty();
      }
    }
    writeHash();
  }

  function makeEntry(key, label, gam, ool, from) {
    return {key, label, from, save: st.game.readSave(gam, ool, label)};
  }

  async function fetchBytes(url) {
    const r = await fetch(url, {cache: 'no-store'});
    if (!r.ok) throw new Error(`${r.status} ${r.statusText || 'error'} for ${url}`);
    return new Uint8Array(await r.arrayBuffer());
  }

  async function fetchOptional(url) {
    try {
      return await fetchBytes(url);
    } catch (err) {
      return null;
    }
  }

  async function listFolder(url) {
    const r = await fetch(url, {cache: 'no-store'});
    if (!r.ok) throw new Error(`the tracker answered ${r.status} ${r.statusText || ''} for ${url}`);
    return r.json();
  }

  /* A file in a folder's listing, whatever its case: the game writes SAVED.GAM, and a server on a case-sensitive
     file system serves a file only under its own name. */
  function listed(entries, name) {
    const want = name.toLowerCase();
    const hit = (entries || []).find(e => e.type === 'file' && e.name.toLowerCase() === want);
    return hit ? hit.name : null;
  }

  function joinUrl(base, path) {
    return path ? `${base}/${path.split('/').map(encodeURIComponent).join('/')}` : base;
  }

  /* Every folder of the tracker's save holding a SAVED.GAM: its own, and its folders' (SCAN_DEPTH deep, past the
     editor's backups and the editor itself). */
  async function scanTracker(serve, list) {
    const found = [];
    let rootName = '';
    const visit = async (path, depth) => {
      const listing = await listFolder(joinUrl(list, path));
      if (!path) rootName = listing.saveFolderName || '';
      const entries = listing.entries || [];
      const gam = listed(entries, 'SAVED.GAM'), ool = listed(entries, 'SAVED.OOL');
      const file = name => joinUrl(serve, path ? `${path}/${name}` : name);
      if (gam) found.push({path, gam: file(gam), ool: ool ? file(ool) : null});
      if (depth >= SCAN_DEPTH) return;
      for (const f of entries.filter(e => e.type === 'folder' && !SKIP_FOLDERS.has(e.name.toLowerCase()))) {
        try {
          await visit(path ? `${path}/${f.name}` : f.name, depth + 1);
        } catch (err) {
          console.warn(`Could not look in ${f.name}:`, err);
        }
      }
    };
    await visit('', 0);
    return {found, rootName};
  }

  /* The saves a source names: GameStateTracker's folder, a folder, or a SAVED.GAM. */
  async function readSource(src) {
    if (src.kind === 'tracker') {
      const serve = src.url.replace(/\/+$/, '');
      const list = serve.replace(/\/files\/serve$/, '/files/list');
      const {found, rootName} = await scanTracker(serve, list);
      if (!found.length) throw new Error('there is no SAVED.GAM in the save GameStateTracker gave, nor in its folders');
      const name = src.name || rootName || 'The save';
      const out = [];
      for (const f of found) {
        const [gam, ool] = await Promise.all([fetchBytes(f.gam), f.ool ? fetchOptional(f.ool) : null]);
        out.push(makeEntry(f.path || 'save', f.path ? `${name} › ${f.path}` : name, gam, ool, 'tracker'));
      }
      return out;
    }
    if (src.kind === 'folder') {
      const base = src.url.replace(/\/+$/, '');
      let gam = await fetchOptional(`${base}/SAVED.GAM`);
      let ool;
      if (gam) {
        ool = await fetchOptional(`${base}/SAVED.OOL`);
      } else {
        gam = await fetchBytes(`${base}/saved.gam`);
        ool = await fetchOptional(`${base}/saved.ool`);
      }
      return [makeEntry('save', src.name || 'The save', gam, ool, 'url')];
    }
    const gam = await fetchBytes(src.url);
    const name = decodeURIComponent(src.url.split(/[?#]/)[0].split('/').pop() || 'SAVED.GAM');
    const oolName = name === name.toLowerCase() ? 'saved.ool' : 'SAVED.OOL';
    const ool = await fetchOptional(new URL(oolName, new URL(src.url, document.baseURI)).href);
    return [makeEntry('save', src.name || name, gam, ool, 'url')];
  }

  function sourceFromAddress() {
    const q = new URLSearchParams(window.location.search);
    const name = q.get('saveName') || '';
    if (q.get('saveRootUrl')) return {kind: 'tracker', url: q.get('saveRootUrl'), name};
    if (q.get('folderUrl')) return {kind: 'folder', url: q.get('folderUrl'), name};
    if (q.get('saveUrl')) return {kind: 'file', url: q.get('saveUrl'), name};
    return null;
  }

  function baseEntry() {
    const base = st.game.baseSave();
    if (base) return {key: 'init', label: 'The game as it begins (INIT.GAM)', from: 'base', save: base};
    const blank = new Uint8Array(st.game.c.SAVED_BYTES);
    return {key: 'init', label: 'No game begun (the game had no INIT.GAM)', from: 'base',
            save: st.game.readSave(blank, null, '')};
  }

  /* Read the saves again from where they came (after playing on): the view stays as it is. */
  async function reload() {
    if (!st.source) return;
    const key = st.saves[st.current] && st.saves[st.current].key;
    ui.reload.disabled = true;
    try {
      const fresh = await readSource(st.source);
      st.saves = [...fresh, ...st.saves.filter(e => e.from === 'files' || e.from === 'base')];
      const i = st.saves.findIndex(e => e.key === key);
      showSave(i >= 0 ? i : firstSave());
      notice('');
    } catch (err) {
      notice(`Could not read the save again: ${esc(err.message)}`, true);
    } finally {
      ui.reload.disabled = false;
    }
  }

  /* SAVED.GAM and SAVED.OOL picked or dropped (any names: the sizes tell them apart too). */
  async function openFiles(files) {
    files = Array.from(files || []);
    if (!files.length) return;
    const c = st.game.c;
    const pick = (name, size, ext) => files.find(f => f.name.toLowerCase() === name) ||
                                      files.find(f => f.size === size && f.name.toLowerCase().endsWith(ext));
    const gamFile = pick('saved.gam', c.SAVED_BYTES, '.gam');
    const oolFile = pick('saved.ool', c.SAVED_OOL_BYTES, '.ool');
    if (!gamFile) {
      notice('Open SAVED.GAM, and SAVED.OOL beside it, from the game\'s save folder (with GOG: cloud_saves). ' +
             `${files.map(f => esc(f.name)).join(', ')} ${files.length === 1 ? 'is' : 'are'} not a save.`, true);
      return;
    }
    try {
      const gam = new Uint8Array(await gamFile.arrayBuffer());
      const ool = oolFile ? new Uint8Array(await oolFile.arrayBuffer()) : null;
      st.opened += 1;
      const now = new Date();
      const label = `${gamFile.name}${oolFile ? ' and ' + oolFile.name : ''}, opened at ${pad(now.getHours())}:${pad(now.getMinutes())}`;
      const e = makeEntry(`file${st.opened}`, label, gam, ool, 'files');
      st.saves.unshift(e);
      showSave(0, null, true);
      notice(oolFile ? '' : 'SAVED.OOL was not opened with SAVED.GAM, so the things on the surface the party is not on ' +
                            'are not shown. Open both together to see them.');
    } catch (err) {
      notice(`Could not read ${esc(gamFile.name)}: ${esc(err.message)}`, true);
    }
  }

  /* A folder dropped on the page: the save files at its top. */
  function droppedFiles(dt) {
    const entries = Array.from(dt.items || [])
      .map(item => (item.webkitGetAsEntry ? item.webkitGetAsEntry() : null)).filter(Boolean);
    const dir = entries.find(e => e.isDirectory);
    if (!dir) return Promise.resolve(Array.from(dt.files || []));
    return new Promise(resolve => {
      const reader = dir.createReader(), all = [];
      const more = () => reader.readEntries(batch => {
        if (batch.length) {
          all.push(...batch);
          more();
          return;
        }
        const wanted = all.filter(e => e.isFile && /^saved\.(gam|ool)$/i.test(e.name));
        Promise.all(wanted.map(e => new Promise(ok => e.file(ok, () => ok(null)))))
          .then(files => resolve(files.filter(Boolean)));
      }, () => resolve([]));
      more();
    });
  }

  function setUpSaves() {
    ui.open.addEventListener('click', () => ui.files.click());
    ui.files.addEventListener('change', () => {
      openFiles(ui.files.files);
      ui.files.value = '';
    });
    ui.reload.addEventListener('click', reload);
    ui.saveChoice.addEventListener('change', () => {
      const i = Number(ui.saveChoice.value);
      if (i !== st.current && st.saves[i]) showSave(i);
    });
    ui.noticeClose.addEventListener('click', () => notice(''));
    let depth = 0;
    const hasFiles = e => Array.from(e.dataTransfer ? e.dataTransfer.types : []).includes('Files');
    window.addEventListener('dragenter', e => {
      if (!hasFiles(e) || !st.game) return;
      depth += 1;
      ui.dropHint.hidden = false;
    });
    window.addEventListener('dragleave', e => {
      if (!hasFiles(e)) return;
      depth = Math.max(0, depth - 1);
      if (!depth) ui.dropHint.hidden = true;
    });
    window.addEventListener('dragover', e => {
      if (!hasFiles(e)) return;
      e.preventDefault();
      e.dataTransfer.dropEffect = 'copy';
    });
    window.addEventListener('drop', e => {
      if (!hasFiles(e)) return;
      e.preventDefault();
      depth = 0;
      ui.dropHint.hidden = true;
      if (st.game) droppedFiles(e.dataTransfer).then(openFiles);
    });
  }

  // -- starting ----------------------------------------------------------------------------------------------
  function showDataNotes() {
    const data = st.game.data, notes = [];
    if (st.standIn) notes.push('The tiles\' pictures (TILES.16) were not found when this page\'s data was made: the maps are drawn with stand-ins.');
    for (const p of data.problems || []) notes.push(p);
    ui.dataNote.textContent = notes.join(' ');
    ui.dataNote.hidden = !notes.length;
  }

  async function start() {
    setUpTheme();
    setUpMouse();
    setUpLists();
    setUpSaves();
    showZoom();
    controls(false);
    resize();
    let data;
    try {
      const r = await fetch(DATA_URL, {cache: 'no-cache'});
      if (!r.ok) throw new Error(`${r.status} ${r.statusText || ''}`.trim());
      data = await r.json();
    } catch (err) {
      mapMessage('<h3>The maps are not made yet</h3><p>This page draws the maps from your own copy of the game, so ' +
                 'they have to be made first: in the editor\'s folder, run <code>make web</code> (or <code>python3 -m ' +
                 'u5save web web/data "path/to/Ultima 5"</code>), then load the page again.</p>' +
                 `<p class="dim">(${esc(DATA_URL)}: ${esc(err.message)})</p>`, true);
      return;
    }
    try {
      st.game = new U5.Game(data);
    } catch (err) {
      mapMessage(`<h3>The maps cannot be read</h3><p>${esc(err.message)}</p>`, true);
      return;
    }
    await loadAtlas();
    controls(true);
    fillMapChoices();
    ui.findGroup.replaceChildren(new Option('Every kind of thing', ''),
                                 ...data.groups.map(([key, name]) => new Option(name, key)));
    showDataNotes();
    const view = readHash();
    st.saves = [baseEntry()];
    st.source = sourceFromAddress();
    if (st.source) {
      mapMessage(`<p>Reading the save${st.source.name ? ` <b>${esc(st.source.name)}</b>` : ''}…</p>`);
      try {
        st.saves = [...await readSource(st.source), ...st.saves];
        mapMessage('');
      } catch (err) {
        mapMessage('');
        notice(`Could not read the save: ${esc(err.message)}. Shown instead: the game as it begins.`, true);
      }
    }
    let i = view.save ? st.saves.findIndex(e => e.key === view.save) : -1;
    if (i < 0) i = firstSave();
    showSave(i, view);
    window.addEventListener('hashchange', () => {
      const v = readHash();
      if (v.map && !(st.map && v.map.equals(st.map) && v.sel && st.selected &&
                     v.sel[0] === st.selected[0] && v.sel[1] === st.selected[1] && v.zoom === st.zoom)) {
        showView(v);
      }
    });
  }

  // for the page's own checks (and a curious console): the state, and the ways in
  window.U5Page = {state: st, showMap, selectSquare, zoomTo, showParty, lookInside, openPlace, followWay, openFiles,
                   reload};

  start();
}());
