/* Ultima V map: what the page shows, worked out from a save.

   Game: the page's data (data/u5-map.json, made by `make web` from the game's own files): the maps, the tiles'
   names, the places, where SAVED.GAM keeps each thing, and the finds that stay where they are, each with the
   rule its state follows.
   Save: SAVED.GAM (and SAVED.OOL, Britannia's and the Underworld's things): where the party is, what is on each
   map, what can still be found.

   This is the editor's own reading of a save (u5save/savegame.py and maps.py), line for line, so the page and the
   editor's Map page agree: the tests (tests/test_web.py) run it under Node on made-up saves and on a real one,
   and check every find, thing and description against the Python. It needs no browser: Node loads it with
   require(), a page with <script> (as window.U5). */
(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.U5 = api;
}(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  'use strict';

  const HERE = 'here', LATER = 'later', GONE = 'gone';
  const MOONSTONE = 0x119, AMULET = 0x1B7, SHARD = 0x1B4, CHEST = 0x101, BOX = 0x10E;

  function fromBase64(text) {
    if (text == null) return null;
    const bin = atob(text);
    const out = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
    return out;
  }

  /* Python's f"{v:#04x}" */
  function hex(v) {
    return '0x' + v.toString(16).padStart(2, '0');
  }

  function ordinal(n) {
    const teen = n % 100 >= 10 && n % 100 <= 20;
    return n + (teen ? 'th' : ({1: 'st', 2: 'nd', 3: 'rd'}[n % 10] || 'th'));
  }

  function capitalise(text) {
    return text.slice(0, 1).toUpperCase() + text.slice(1);
  }

  /* 'an oaken barrel' -> 'the oaken barrel' (maps.the) */
  function the(name) {
    for (const a of ['a ', 'an ', 'A ', 'An ']) {
      if (name.startsWith(a)) return 'the ' + name.slice(a.length);
    }
    return name.toLowerCase().startsWith('the ') ? name : 'the ' + name.toLowerCase();
  }

  /* Python's tuple order, for the sort keys below */
  function compareKeys(a, b) {
    const n = Math.min(a.length, b.length);
    for (let i = 0; i < n; i++) {
      const x = a[i], y = b[i];
      if (Array.isArray(x)) {
        const c = compareKeys(x, y);
        if (c) return c;
      } else if (x < y) {
        return -1;
      } else if (x > y) {
        return 1;
      }
    }
    return a.length - b.length;
  }

  /* -- the places' names on the surfaces (maps.label_pad, maps.label_layout) ----------------------------- */
  /* The dark edge around a name px pixels high, which keeps it readable on any ground. */
  function labelPad(px) {
    return Math.max(2, px / 6);
  }

  function overlap(ax, ay, aw, ah, bx, by, bw, bh) {
    return ax < bx + bw && bx < ax + aw && ay < by + bh && by < ay + ah;
  }

  /* Where each name goes on a map `size` squares a side drawn `zoom` pixels a square, the names px pixels high:
     below its place, else above it, to its right or to its left, wherever it stays on the map, crowds no name
     placed before it and covers no other place. A name with nowhere to go is left out; it comes back zoomed in,
     where the names have room. measure(text, px) is how wide text is written px pixels high. Each spot is
     {label, x, y, w, h}: the box the name takes, in the map's pixels. */
  function labelLayout(labels, zoom, size, px, measure) {
    const pad = labelPad(px), gap = Math.max(1, zoom / 8), h = px + 2 * pad, edge = size * zoom;
    const placed = [];
    for (const label of labels) {
      const w = measure(label.name, px) + 2 * pad;
      const left = label.x * zoom, top = label.y * zoom;
      const across = Math.min(Math.max(left + zoom / 2 - w / 2, 0), edge - w);
      const middle = top + zoom / 2 - h / 2;
      for (const [x, y] of [[across, top + zoom + gap], [across, top - gap - h],
                            [left + zoom + gap, middle], [left - gap - w, middle]]) {
        if (x < 0 || y < 0 || x + w > edge || y + h > edge) continue;
        if (placed.some(s => overlap(x, y, w, h, s.x, s.y, s.w, s.h))) continue;
        if (labels.some(o => (o.x !== label.x || o.y !== label.y) &&
                             overlap(x, y, w, h, o.x * zoom, o.y * zoom, zoom, zoom))) continue;
        placed.push({label, x, y, w, h});
        break;
      }
    }
    return placed;
  }

  class MapId {
    constructor(location, z) {
      this.location = location;
      this.z = z;
    }

    get key() {
      return `${this.location},${this.z}`;
    }

    equals(other) {
      return other != null && other.location === this.location && other.z === this.z;
    }

    static parse(text) {
      const m = /^(-?\d+),(-?\d+)$/.exec(String(text || '').trim());
      return m ? new MapId(Number(m[1]), Number(m[2])) : null;
    }
  }

  /* ------------------------------------------------------------------------------------------------------- */
  class Game {
    constructor(data) {
      if (!data || data.format !== 1) throw new Error('This page\'s data is from another version of the editor: run make web again.');
      this.data = data;
      const c = this.c = data.const;
      this.locations = new Map(data.locations.map(l => [l.loc, l]));
      this.surfaces = new Map();
      for (const [z, text] of Object.entries(data.surfaces)) this.surfaces.set(Number(z), fromBase64(text));
      this.towns = new Map();
      for (const [loc, floors] of Object.entries(data.places)) {
        for (const [z, text] of Object.entries(floors)) this.towns.set(`${loc},${z}`, fromBase64(text));
      }
      this.dungeons = new Map();
      for (const [loc, text] of Object.entries(data.dungeons)) this.dungeons.set(Number(loc), fromBase64(text));
      this.ranks = new Map();
      for (const [group, kinds] of Object.entries(data.sorts)) {
        kinds.forEach((kind, i) => this.ranks.set(`${group}\u0000${kind}`, i));
      }
      this.groupOrder = new Map(data.groups.map(([key], i) => [key, i]));
      this.groupNames = new Map(data.groups);
      this.vehicles = new Set(data.vehicleTiles);
      this.pirates = new Set(data.pirateTiles);
      this.containers = new Set(data.containers);
      this.underworldPlaces = new Set(data.underworldPlaces);
      this.BRITANNIA_MAP = new MapId(c.OUTSIDE, c.BRITANNIA);
      this.UNDERWORLD_MAP = new MapId(c.OUTSIDE, c.UNDERWORLD);
      // the ways that stay as they are: E)nter and the falls on each surface, each place's ladders, stairs, grates
      const way = ([[loc, z], x, y, [toLoc, toZ], tx, ty, how, rise, need, rule]) => ({
        map: new MapId(loc, z), x, y, to: new MapId(toLoc, toZ), tx, ty, how, rise, need, state: '', rule});
      this.surfaceWayList = new Map(Object.entries(data.surfaceWays || {}).map(([z, ways]) => [Number(z), ways.map(way)]));
      this.townWayList = new Map(Object.entries(data.townWays || {}).map(([loc, ways]) => [Number(loc), ways.map(way)]));
    }

    /* -- maps ----------------------------------------------------------------------------------------- */
    surface(z) {
      return z === this.c.UNDERWORLD ? this.UNDERWORLD_MAP : this.BRITANNIA_MAP;
    }

    isSurface(m) {
      return m.location === this.c.OUTSIDE;
    }

    isDungeon(loc) {
      return loc >= this.c.FIRST_DUNGEON && loc <= this.c.DOOM;
    }

    mapSize(m) {
      if (this.isSurface(m)) return this.c.MAP_W;
      return this.isDungeon(m.location) ? this.c.DUNGEON_W : this.c.TOWN_W;
    }

    /* The maps of a location: both surfaces for 0, every floor of a place, every level of a dungeon. */
    floors(loc) {
      if (loc === this.c.OUTSIDE) return [this.BRITANNIA_MAP, this.UNDERWORLD_MAP];
      const l = this.locations.get(loc);
      return l ? l.floors.map(([z]) => new MapId(loc, z)) : [];
    }

    floorRange(loc) {
      if (this.isDungeon(loc)) return [0, this.c.DUNGEON_LEVELS - 1];
      const l = this.locations.get(loc);
      if (!l || loc > 32) return [0, 0];
      return [l.floors[0][0], l.floors[l.floors.length - 1][0]];
    }

    locationName(loc) {
      const names = this.data.locationNames;
      return loc >= 0 && loc < names.length ? names[loc] : `Location ${hex(loc)}`;
    }

    floorName(loc, z) {
      if (loc === this.c.OUTSIDE) return '';
      if (this.isDungeon(loc)) return `Level ${z + 1}`;
      return this.data.floorNames[String(z)] || `Floor ${z}`;
    }

    worldName(z) {
      return this.data.worldNames[String(z)] || `world ${hex(z)}`;
    }

    /* 'Britannia', 'the Underworld', 'Castle British, 1st floor', 'Deceit, level 3', 'Minoc' ... */
    mapName(m) {
      if (this.isSurface(m)) return this.worldName(m.z);
      const [lo, hi] = this.floorRange(m.location);
      if (lo === hi) return this.locationName(m.location);
      return `${this.locationName(m.location)}, ${this.floorName(m.location, m.z).toLowerCase()}`;
    }

    placeWorld(loc) {
      return this.underworldPlaces.has(loc) ? this.c.UNDERWORLD : this.c.BRITANNIA;
    }

    inWorld(loc, z) {
      if (this.underworldPlaces.has(loc)) return z === this.c.UNDERWORLD;
      return z === this.c.BRITANNIA || (loc >= this.c.FIRST_DUNGEON && loc < this.c.DOOM);
    }

    world(z) {
      return this.surfaces.get(z === this.c.UNDERWORLD ? this.c.UNDERWORLD : this.c.BRITANNIA) || null;
    }

    townMap(loc, z) {
      return this.towns.get(`${loc},${z}`) || null;
    }

    /* The names to write on surface z, most important first (maps.place_labels): [{name, x, y, rank}]. */
    placeLabels(z) {
      return (this.data.labels[String(z)] || []).map(([name, x, y, rank]) => ({name, x, y, rank}));
    }

    /* How tall the names are at a zoom (maps.LABEL_PX). */
    labelPx(zoom) {
      return this.data.labelPx[String(zoom)];
    }

    /* Where the names go on surface z at a zoom (maps.label_layout). */
    labelLayout(z, zoom, measure) {
      return labelLayout(this.placeLabels(z), zoom, this.c.MAP_W, this.labelPx(zoom), measure);
    }

    tileName(t) {
      const names = this.data.tileNames;
      return t >= 0 && t < names.length ? names[t] : `Tile 0x${t.toString(16).padStart(3, '0')}`;
    }

    /* What dungeon square v is, in the dungeon at loc: [what it is, the tile under it, the tiles on top, a letter
       for what no tile shows] (maps.dungeon_square). */
    dungeonSquare(loc, v) {
      return this.data.dungeonSquares[String(this.data.dungeonKinds[String(loc)])][v];
    }

    dungeonPicture(loc, level) {
      const n = this.c.DUNGEON_W;
      const pic = {size: n, tiles: new Array(n * n).fill(0), tops: new Map(), badges: new Map(), names: new Map()};
      for (let i = 0; i < level.length; i++) {
        const key = `${i % n},${Math.floor(i / n)}`;
        const [name, base, tops, badge] = this.dungeonSquare(loc, level[i]);
        pic.tiles[i] = base;
        if (tops.length) pic.tops.set(key, tops);
        if (badge) pic.badges.set(key, badge);
        pic.names.set(key, name);
      }
      return pic;
    }

    /* -- the ways between the maps (maps.py: the ways) --------------------------------------------------- */
    /* Map m as a way from location here names it: 'level 2', 'the 1st floor' in the same place; 'Britannia',
       'Hythloth, level 8', 'Minoc, ground floor' anywhere else. */
    mapWords(m, here) {
      if (this.isSurface(m) || m.location !== here) return this.mapName(m);
      if (this.isDungeon(m.location)) return `level ${m.z + 1}`;
      return 'the ' + this.floorName(m.location, m.z).toLowerCase();
    }

    /* Where a way leads: 'level 2 at 1, 1', 'the Underworld at 239, 240' ... */
    wayTo(w) {
      return `${this.mapWords(w.to, w.map.location)} at ${w.tx}, ${w.ty}`;
    }

    /* Where a way starts, as the map it leads to names it. */
    wayFrom(w) {
      return `${this.mapWords(w.map, w.to.location)} at ${w.x}, ${w.y}`;
    }

    wayText(w) {
      return `${w.how} → ${this.wayTo(w)}`;
    }

    arrivalText(w) {
      return `${w.how} from ${this.wayFrom(w)}`;
    }

    /* Does a way lead out of the place it starts in, or to the other surface? */
    leaves(w) {
      return w.to.location !== w.map.location || this.isSurface(w.to);
    }

    /* Every way between the levels of dungeon loc and out of it, its eight levels as they are: the ladders, the pits,
       the holes a grapple climbs to, and the ladders and grates of its rooms (maps.dungeon_ways). */
    dungeonWays(loc, levels) {
      const c = this.c, n = c.DUNGEON_W * c.DUNGEON_W, out = [];
      const rooms = this.data.roomLadders ? this.data.roomLadders[String(loc)] : null;
      const [sx, sy] = this.locations.get(loc).square;
      const add = (z, x, y, to, tx, ty, how, rise, need, rule) => out.push(
        {map: new MapId(loc, z), x, y, to, tx, ty, how, rise, need: need || '', state: '', rule: rule || []});
      const climb = (z, x, y, rise, how, need, rule) => {
        const nz = z - rise;
        if (nz < 0) add(z, x, y, this.BRITANNIA_MAP, sx, sy, how, rise, need, rule);
        else if (nz >= c.DUNGEON_LEVELS) add(z, x, y, this.UNDERWORLD_MAP, sx, sy, how, rise, need, rule);
        else add(z, x, y, new MapId(loc, nz), x, y, how, rise, need, rule);
      };
      const end = Math.min(levels.length, c.DUNGEON_BYTES);
      for (let i = 0; i < end; i++) {
        const v = levels[i], z = Math.floor(i / n), sq = i % n;
        const x = sq % c.DUNGEON_W, y = Math.floor(sq / c.DUNGEON_W), hi = v & 0xF0;
        if (hi === 0x10 || hi === 0x30) climb(z, x, y, 1, 'K)limb the ladder up');
        else if (v < 0x90 && (v & 0x08) && (v & 0xF7) !== 0x61) {
          climb(z, x, y, 1, 'K)limb up with a grapple', 'Only with a grapple.', ['grapple']);
        }
        if (hi === 0x20 || hi === 0x30) {
          climb(z, x, y, -1, 'K)limb the ladder down');
        } else if ((v & 0xF7) === 0x60) {
          climb(z, x, y, -1, 'K)limb down the pit');
        } else if ((v & 0xF7) === 0x61) {
          let nz = z + 1;                           // falling on through the hidden pits below
          while (nz < c.DUNGEON_LEVELS && (levels[nz * n + sq] & 0xF7) === 0x61) nz++;
          if (nz < c.DUNGEON_LEVELS) add(z, x, y, new MapId(loc, nz), x, y, 'Step onto the hidden pit: the party falls', -1);
        }
        if ((hi === 0xF0 || hi === 0xA0) && rooms) {
          const [up, down] = rooms[v & 0x0F];
          const need = hi === 0xF0 ? 'Going in starts the room\'s fight.' : '';
          if (up) climb(z, x, y, 1, 'In the room, K)limb the ladder up', need);
          if (down) climb(z, x, y, -1, 'In the room, K)limb ' + (down === c.GRATE ? 'down the grate' : 'the ladder down'), need);
        }
      }
      return out;
    }

    /* Off any edge of floor z of place loc (1-32): out onto its square of the surface it lies on (x, y -1). */
    edgeWay(loc, z) {
      const l = this.locations.get(loc), [x, y] = l.square;
      return {map: new MapId(loc, z), x: -1, y: -1, to: this.surface(l.world), tx: x, ty: y,
              how: 'Walk off any edge, and answer Y)es', rise: 0, need: '', state: '', rule: []};
    }

    /* The ways off surface z: E)nter into each place there, and on Britannia the falls into the Underworld. */
    surfaceWays(z) {
      return this.surfaceWayList.get(z === this.c.UNDERWORLD ? this.c.UNDERWORLD : this.c.BRITANNIA) || [];
    }

    /* The ladders, grates and stairs of floor z of place loc. */
    townWays(loc, z) {
      return (this.townWayList.get(loc) || []).filter(w => w.map.z === z);
    }

    /* Where E)nter from surface z puts the party in place loc: [map, x, y] (maps.entrance). A place on the other
       surface only is entered from there. */
    entrance(loc, z) {
      const c = this.c, other = z === c.UNDERWORLD ? c.BRITANNIA : c.UNDERWORLD;
      const w = [z, other].map(zz => this.surfaceWays(zz).find(e => e.to.location === loc)).find(Boolean);
      return w ? [w.to, w.tx, w.ty] : [new MapId(loc, 0), 0, 0];
    }

    transportKind(t) {
      const hit = this.data.transports.find(([, , tiles]) => tiles.includes(t));
      return hit ? hit[0] : null;
    }

    transportName(t) {
      const hit = this.data.transports.find(([, , tiles]) => tiles.includes(t));
      return hit ? hit[1] : `Unknown (${hex(t)})`;
    }

    /* 'vehicle' (a horse, carpet, ship or skiff to board), 'creature' or 'thing' (world.Thing.kind) */
    thingKind(tile) {
      if (this.vehicles.has(tile)) return 'vehicle';
      if (tile >= 0x140 || this.pirates.has(tile)) return 'creature';
      return 'thing';
    }

    contents(i) {
      return i == null ? null : this.data.chests.contents[i];
    }

    rank(group, kind) {
      const r = this.ranks.get(`${group}\u0000${kind}`);
      return r === undefined ? (this.data.sorts[group] || []).length : r;
    }

    /* The list's order: by sort of thing (the groups in turn, each sort in the game's own order), then by place
       (the surfaces first, then the places and dungeons by number), floor, row and column (maps.find_order). */
    findOrder(f) {
      const m = f.map;
      const where = this.isSurface(m) ? [m.location, m.z === this.c.BRITANNIA ? 0 : 1] : [m.location, m.z];
      const g = this.groupOrder.has(f.group) ? this.groupOrder.get(f.group) : this.groupOrder.size;
      return [g, this.rank(f.group, f.kind), f.kind, where, f.y, f.x, f.order];
    }

    sortFinds(finds) {
      const keyed = finds.map((f, i) => [this.findOrder(f), i, f]);
      keyed.sort((a, b) => compareKeys(a[0], b[0]) || a[1] - b[1]);
      return keyed.map(k => k[2]);
    }

    /* The game as it begins (INIT.GAM), or null when the game's folder had none. */
    baseSave() {
      const gam = fromBase64(this.data.init.gam);
      return gam ? new Save(this, gam, fromBase64(this.data.init.ool), 'INIT.GAM') : null;
    }

    readSave(gam, ool, name) {
      return new Save(this, gam, ool, name);
    }
  }

  /* ------------------------------------------------------------------------------------------------------- */
  class Save {
    constructor(game, gam, ool, name) {
      const c = game.c;
      gam = gam instanceof Uint8Array ? gam : new Uint8Array(gam);
      if (gam.length !== c.SAVED_BYTES) {
        throw new Error(`SAVED.GAM should hold ${c.SAVED_BYTES} bytes; it has ${gam.length}`);
      }
      if (ool == null) {
        ool = new Uint8Array(c.SAVED_OOL_BYTES);
        this.noOol = true;
      } else {
        ool = ool instanceof Uint8Array ? ool : new Uint8Array(ool);
        if (ool.length !== c.SAVED_OOL_BYTES) {
          throw new Error(`SAVED.OOL should hold ${c.SAVED_OOL_BYTES} bytes; it has ${ool.length}`);
        }
        this.noOol = false;
      }
      this.game = game;
      this.c = c;
      this.gam = gam;
      this.ool = ool;
      this.name = name || 'SAVED.GAM';
    }

    /* -- SAVED.GAM's fields (saved.SavedGame) ------------------------------------------------------- */
    get(key) {
      const f = this.game.data.header[key];
      if (!f) throw new Error(`no field ${key}`);
      let v = 0;
      for (let i = f[1] - 1; i >= 0; i--) v = v * 256 + this.gam[f[0] + i];
      return v;
    }

    flag(key) {
      if (key.startsWith('stone_')) return this.get(key) === this.c.HAVE;
      return this.get(key) !== 0;
    }

    started() {
      return this.gam[this.c.RECORDS_AT] !== 0;
    }

    get members() {
      return this.get('members');
    }

    record(i) {
      const c = this.c, base = c.RECORDS_AT + i * c.RECORD_SIZE;
      const field = key => {
        const [off, size] = this.game.data.record[key];
        let v = 0;
        for (let k = size - 1; k >= 0; k--) v = v * 256 + this.gam[base + off + k];
        return v;
      };
      let name = '';
      for (let k = 0; k < c.NAME_FIELD && this.gam[base + k]; k++) name += String.fromCharCode(this.gam[base + k]);
      const choices = this.game.data.choices;
      const cls = field('class'), status = field('status');
      return {index: i, name, level: field('level'), hp: field('hp'), maxHp: field('max_hp'),
              className: choices.class[String(cls)] || `Class ${hex(cls)}`,
              statusName: choices.status[String(status)] || hex(status)};
    }

    /* The party, in its order (none before a game is started). */
    party() {
      if (!this.started()) return [];
      const n = Math.max(0, Math.min(this.members, this.c.PARTY_MAX));
      return Array.from({length: n}, (_, i) => this.record(i));
    }

    found(index) {
      return Boolean(this.gam[this.c.HIDDEN_FOUND + (index >> 3)] & (1 << (index & 7)));
    }

    /* Is entry slot of place loc's .NPC block gone for good (killed, or taken)? */
    gone(loc, slot) {
      if (!(loc >= 1 && loc <= 32) || !(slot >= 0 && slot < 32)) return false;
      const at = this.c.NPC_GONE + 4 * loc;
      const mask = (this.gam[at] | (this.gam[at + 1] << 8) | (this.gam[at + 2] << 16) | (this.gam[at + 3] << 24)) >>> 0;
      return Boolean((mask >>> slot) & 1);
    }

    stone(v) {
      const k = this.game.data.keys.stone[v];
      const have = this.get(`${k}_have`);
      const z = this.get(`${k}_z`);
      return {virtue: v, x: this.get(`${k}_x`), y: this.get(`${k}_y`), carried: have === this.c.HAVE, z,
              location: have === this.c.HAVE ? this.c.OUTSIDE : have, floor: z > 127 ? z - 256 : z,
              name: `Moonstone of ${this.game.data.virtues[v]}`};
    }

    shadowlordDestroyed(i) {
      return this.get(this.game.data.keys.shadowlord[i]) === this.c.SHADOWLORD_GONE;
    }

    dungeonOpen(d) {
      return Boolean(this.get(this.game.data.keys.dungeon[d]) & this.c.DUNGEON_OPEN);
    }

    shrineState(v) {
      return this.get(this.game.data.keys.shrine[v]);
    }

    liveDungeon() {
      if (!this.game.isDungeon(this.location)) return null;
      return this.gam.subarray(this.c.DUNGEON_LIVE, this.c.DUNGEON_LIVE + this.c.DUNGEON_BYTES);
    }

    /* -- where the party is ---------------------------------------------------------------------------- */
    get location() {
      return this.get('location');
    }

    get outdoors() {
      return this.location === this.c.OUTSIDE;
    }

    get transport() {
      return this.get('transport');
    }

    get position() {
      return [this.get('x'), this.get('y')];
    }

    /* The surface the party is on, or that the place it is in lies on. */
    get world() {
      if (this.outdoors) return this.get('z') === this.c.UNDERWORLD ? this.c.UNDERWORLD : this.c.BRITANNIA;
      return this.game.placeWorld(this.location);
    }

    /* z as a floor of a place (a basement is -1) or a dungeon's level (0-7). */
    get floor() {
      const z = this.get('z');
      return z > 127 ? z - 256 : z;
    }

    where() {
      const g = this.game, loc = this.location;
      if (loc === this.c.OUTSIDE) {
        const [x, y] = this.position;
        return `in ${g.worldName(this.world)} at ${x}, ${y}`;
      }
      if (loc === 0xFF) return 'in combat, camping or at a shrine';
      if (g.isDungeon(loc)) return `in ${g.locationName(loc)}, level ${this.get('z') + 1}`;
      const [lo, hi] = g.floorRange(loc);
      if (lo !== hi) return `in ${g.locationName(loc)}, ${g.floorName(loc, this.floor).toLowerCase()}`;
      return `in ${g.locationName(loc)}`;
    }

    /* -- the things on the surfaces (savegame.SaveGame) -------------------------------------------- */
    /* SAVED.GAM's table where the party is outdoors, SAVED.OOL's for the other surface (and for both while the
       party is in a place). */
    table(z) {
      const c = this.c;
      if (this.outdoors && this.world === z) return {bytes: this.gam, base: c.OBJECTS_AT, file: 'SAVED.GAM'};
      const under = z === c.UNDERWORLD;
      return {bytes: this.ool, base: under ? c.OOL_BYTES : 0, file: `SAVED.OOL (${this.game.worldName(under ? c.UNDERWORLD : c.BRITANNIA)})`};
    }

    /* What is on surface z: slots 1-31 that are in use. */
    things(z) {
      const t = this.table(z), c = this.c, out = [];
      for (let slot = 1; slot < c.SLOTS; slot++) {
        const at = t.base + slot * c.SLOT_SIZE;
        const raw = t.bytes.subarray(at, at + c.SLOT_SIZE);
        if (!raw[0]) continue;
        out.push({slot, raw, tile: 0x100 + raw[0], x: raw[2], y: raw[3], z: raw[4],
                  kind: this.game.thingKind(0x100 + raw[0])});
      }
      return out;
    }

    tileAt(z, x, y) {
      const world = this.game.world(z), n = this.c.MAP_W;
      if (!world || !(x >= 0 && x < n && y >= 0 && y < n)) return null;
      return world[(y & 0xFF) * n + (x & 0xFF)];
    }

    /* Where the map of surface z shows the party: its square outdoors, or the square of the place it is in. */
    partySquare(z) {
      if (this.outdoors) return this.world === z ? this.position : null;
      const loc = this.location, l = this.game.locations.get(loc);
      if (loc >= 1 && loc <= this.c.DOOM && l && this.game.inWorld(loc, z)) return l.square.slice();
      return null;
    }

    /* Where map m shows the party: its square outdoors (or the square of the place it is in), its square on the
       floor or level it is on. */
    partyOn(m) {
      if (!this.started()) return null;
      if (this.game.isSurface(m)) return this.partySquare(m.z);
      if (this.location === m.location && this.floor === m.z) {
        const [x, y] = this.position, n = this.game.mapSize(m);
        return x < n && y < n ? [x, y] : null;
      }
      return null;
    }

    /* The map the party is on (outdoors: its surface). */
    partyMap() {
      const loc = this.location;
      if (loc === this.c.OUTSIDE || !(loc >= 1 && loc <= this.c.DOOM)) return this.game.surface(this.world);
      const [lo, hi] = this.game.floorRange(loc);
      return new MapId(loc, Math.max(lo, Math.min(hi, this.floor)));
    }

    /* A dungeon's eight levels: as they are now for the one the party is in, else as each visit begins. */
    dungeonLevels(loc) {
      const live = this.location === loc ? this.liveDungeon() : null;
      if (live && live.some(v => v)) return live;
      return this.game.dungeons.get(loc) || null;
    }

    /* Map m as the editor draws it: {size, tiles, tops, badges, names}, or null without its file. */
    picture(m) {
      const g = this.game, c = this.c;
      if (g.isSurface(m)) {
        const world = g.world(m.z);
        return world ? {size: c.MAP_W, tiles: world, tops: new Map(), badges: new Map(), names: new Map()} : null;
      }
      if (g.isDungeon(m.location)) {
        const levels = this.dungeonLevels(m.location);
        if (!levels || !(m.z >= 0 && m.z < c.DUNGEON_LEVELS)) return null;
        const n = c.DUNGEON_W * c.DUNGEON_W;
        return g.dungeonPicture(m.location, levels.subarray(m.z * n, (m.z + 1) * n));
      }
      const raw = g.townMap(m.location, m.z);
      return raw ? {size: c.TOWN_W, tiles: raw, tops: new Map(), badges: new Map(), names: new Map()} : null;
    }

    tileOn(m, x, y) {
      const g = this.game, size = g.mapSize(m);
      if (!(x >= 0 && x < size && y >= 0 && y < size)) return null;
      if (g.isSurface(m)) return this.tileAt(m.z, x, y);
      if (!g.isDungeon(m.location)) {
        const raw = g.townMap(m.location, m.z);
        return raw ? raw[y * this.c.TOWN_W + x] : null;
      }
      const pic = this.picture(m);
      return pic ? pic.tiles[y * pic.size + x] : null;
    }

    /* [x, y, tile] of the things to draw on map m: a surface's object table, with the Underworld's treasures while
       they lie there; what a place puts down that is still there; nothing in a dungeon (its chests are part of its
       squares). */
    mapThings(m) {
      const g = this.game, c = this.c, data = g.data;
      if (g.isSurface(m)) {
        const out = this.things(m.z).map(t => [t.x, t.y, t.tile]);
        if (m.z === c.UNDERWORLD && data.shardSquares) {
          const have = new Set(out.map(([x, y]) => `${x},${y}`));
          const treasures = [[...data.amuletSquare, AMULET, this.flag('amulet')]];
          data.shardSquares.forEach(([x, y], i) => {
            treasures.push([x, y, SHARD, this.flag(data.keys.shard[i]) || this.shadowlordDestroyed(i)]);
          });
          for (const [x, y, t, gone] of treasures) {
            if (!gone && !have.has(`${x},${y}`)) out.push([x, y, t]);
          }
        }
        return out;
      }
      if (g.isDungeon(m.location)) return [];
      const out = [];
      for (const [slot, x, y, z, tile] of data.npcThings[String(m.location)] || []) {
        if (z !== m.z) continue;
        const flag = data.thingFlags[String(tile)];
        if ((flag && this.flag(flag)) || ((tile === BOX || tile >= 0x100 + c.NPC_GONE_KEPT) && this.gone(m.location, slot))) continue;
        out.push([x, y, tile]);
      }
      return out;
    }

    /* Where moonstones lie buried on map m. */
    buriedStones(m) {
      const g = this.game, out = [];
      for (let v = 0; v < g.data.virtues.length; v++) {
        const st = this.stone(v);
        if (st.carried) continue;
        const here = (st.location === this.c.OUTSIDE && g.isSurface(m) && st.z === m.z) ||
                     (st.location !== this.c.OUTSIDE && st.location === m.location && st.floor === m.z);
        if (here) out.push([st.x, st.y]);
      }
      return out;
    }

    /* The townes, castles, keeps, huts, lighthouses and dungeons, the shrines and the buried moonstones of
       surface z: {name, tile, x, y, note, location, world}. */
    places(z) {
      const g = this.game, c = this.c, data = g.data, out = [];
      for (let loc = 1; loc <= c.DOOM; loc++) {
        if (!g.inWorld(loc, z)) continue;
        const l = g.locations.get(loc);
        const [x, y] = l.square;
        const tile = this.tileAt(z, x, y);
        let note = l.note;
        if (l.dungeon !== null) note += `: ${this.dungeonOpen(l.dungeon) ? 'open' : 'sealed'} (${l.word})`;
        out.push({name: l.name, tile: tile !== null ? tile : 0x14, x, y, note, location: loc, world: z});
      }
      if (z === c.BRITANNIA) {
        data.shrineSquares.forEach((sq, v) => {
          if (!sq) return;
          const state = data.shrineStates[String(this.shrineState(v))] || '?';
          const tile = this.tileAt(z, sq[0], sq[1]);
          out.push({name: `Shrine of ${data.virtues[v]}`, tile: tile !== null ? tile : 0x19, x: sq[0], y: sq[1],
                    note: state, location: 0, world: z});
        });
      }
      for (let v = 0; v < data.virtues.length; v++) {
        const s = this.stone(v);
        if (!s.carried && s.location === c.OUTSIDE && s.z === z) {
          out.push({name: s.name, tile: MOONSTONE, x: s.x, y: s.y, note: 'Buried: a moongate rises here at night',
                    location: 0, world: z});
        }
      }
      return out;
    }

    placeAt(z, x, y) {
      const all = this.places(z);
      return all.find(p => p.x === x && p.y === y && p.location) || all.find(p => p.x === x && p.y === y) || null;
    }

    describeSquare(z, x, y) {
      const tile = this.tileAt(z, x, y);
      if (tile === null) return '';
      const ground = this.game.tileName(tile);
      const place = this.placeAt(z, x, y);
      if (place) return `${place.name} (${ground.toLowerCase()})`;
      const t = this.things(z).find(t => t.x === x && t.y === y);
      if (t) return `${this.game.tileName(t.tile)}, object slot ${t.slot} (on ${ground.toLowerCase()})`;
      return ground;
    }

    /* What is at x, y of map m, in words. */
    describeOn(m, x, y) {
      const g = this.game;
      if (g.isSurface(m)) return this.describeSquare(m.z, x, y);
      const tile = this.tileOn(m, x, y);
      if (tile === null) return '';
      if (g.isDungeon(m.location)) {
        const pic = this.picture(m);
        return capitalise(pic ? (pic.names.get(`${x},${y}`) || '') : '');
      }
      const ground = g.tileName(tile);
      const thing = this.mapThings(m).find(([tx, ty]) => tx === x && ty === y);
      return thing ? `${g.tileName(thing[2])} (on ${ground.toLowerCase()})` : ground;
    }

    /* The furniture at x, y of a place that S)earch looks in ('A heavy footlocker'), or ''. */
    container(m, x, y) {
      const g = this.game;
      if (g.isSurface(m) || g.isDungeon(m.location)) return '';
      const tile = this.tileOn(m, x, y);
      return tile !== null && g.containers.has(tile) ? g.tileName(tile) : '';
    }

    /* -- the ways between the maps (maps.ways) -------------------------------------------------------- */
    /* Why a way with this rule is shut in this save, or '' when it is open (maps.way_state). */
    wayState(rule) {
      if (!rule || !rule.length) return '';
      if (rule[0] === 'grapple') return this.get('grapple') ? '' : 'The party has no grapple.';
      const d = rule[1];
      if (!this.dungeonOpen(d)) {
        const word = this.game.locations.get(this.c.FIRST_DUNGEON + d).word;
        return `Sealed: its entrance has collapsed. Y)ell ${word} beside it to open it.`;
      }
      if (rule[0] === 'doom') {
        const all = this.game.data.shards.length;
        let n = 0;
        for (let i = 0; i < all; i++) if (this.shadowlordDestroyed(i)) n++;
        if (n < all) return `Not yet: ${n} of the three Shadowlords destroyed.`;
      }
      return '';
    }

    stated(ways) {
      return ways.map(w => (w.rule && w.rule.length ? Object.assign({}, w, {state: this.wayState(w.rule)}) : w));
    }

    /* Every way between the levels of a dungeon and out of it, its levels as they are now. */
    allDungeonWays(loc) {
      const levels = this.dungeonLevels(loc);
      return levels ? this.game.dungeonWays(loc, levels) : [];
    }

    /* Every way from map m to another, as the save stands: E)nter and the falls on a surface, the ladders, stairs,
       grates, pits and rooms of a place or dungeon (a place's edges: Game.edgeWay). */
    ways(m) {
      const g = this.game;
      let found;
      if (g.isSurface(m)) found = g.surfaceWays(m.z);
      else if (g.isDungeon(m.location)) found = this.allDungeonWays(m.location).filter(w => w.map.equals(m));
      else found = g.townWays(m.location, m.z);
      return this.stated(found);
    }

    /* The ways onto map m from another place or surface: E)nter from each surface, the falls. */
    arrivals(m) {
      const g = this.game, c = this.c;
      return this.stated([c.BRITANNIA, c.UNDERWORLD].flatMap(z => g.surfaceWays(z)).filter(w => w.to.equals(m)));
    }

    /* The ways into place or dungeon loc from the surfaces. */
    waysIn(loc) {
      const g = this.game, c = this.c;
      return this.stated([c.BRITANNIA, c.UNDERWORLD].flatMap(z => g.surfaceWays(z)).filter(w => w.to.location === loc));
    }

    /* The ways out of place or dungeon loc, from any floor: a dungeon's to the surfaces; a place's edges. */
    waysOut(loc) {
      const g = this.game;
      if (g.isDungeon(loc)) return this.stated(this.allDungeonWays(loc).filter(w => g.leaves(w)));
      return loc >= 1 && loc <= 32 ? [g.edgeWay(loc, 0)] : [];
    }

    /* -- the finds (maps.finds) ---------------------------------------------------------------------- */
    /* Is a find that stays where it is there now? [status, state], as its rule and the save have it. */
    ruleState(rule) {
      if (!rule) return [HERE, ''];
      const day = this.get('day');
      switch (rule[0]) {
        case 'found':
          return this.found(rule[1]) ? [GONE, 'Found already.'] : [HERE, ''];
        case 'keys': {
          const keys = this.get('keys');
          return keys ? [LATER, `Not while the party has keys (${keys}).`] : [HERE, ''];
        }
        case 'skull':
          return this.get('skull_key_day') === day ? [LATER, `Taken today (day ${day}): back tomorrow.`] : [HERE, ''];
        case 'glass': {
          const have = this.get(rule[1]);
          return have ? [LATER, `Not while the party has one (${have}).`] : [HERE, ''];
        }
        case 'harvest':
          return this.get(`harvest_${rule[1]}`) === day
            ? [LATER, `Picked today (day ${day}): back at a later midnight.`] : [HERE, ''];
        case 'amulet':
          return this.flag('amulet') ? [GONE, 'Carried by the party.'] : [HERE, ''];
        case 'shard':
          if (this.flag(this.game.data.keys.shard[rule[1]])) return [GONE, 'Carried by the party.'];
          if (this.shadowlordDestroyed(rule[1])) return [GONE, 'Used up: its Shadowlord is destroyed.'];
          return [HERE, ''];
        case 'thing':
          if (this.flag(rule[1])) return [GONE, 'Carried by the party.'];
          if (this.gone(rule[2], rule[3])) return [GONE, 'Taken.'];
          return [HERE, ''];
        default:
          return [HERE, ''];
      }
    }

    /* Everything to find, on every map, as the save stands now: {key, map, x, y, tile, name, how, group, source,
       status, state, note, order, index, kind, contents}. */
    finds() {
      const g = this.game, c = this.c, data = g.data, out = [];
      const add = (f) => out.push(Object.assign({status: HERE, state: '', note: '', order: 0, index: -1,
                                                 kind: '', contents: null}, f));
      for (const f of data.finds) {
        const [status, state] = this.ruleState(f.rule);
        add({key: f.key, map: new MapId(f.map[0], f.map[1]), x: f.x, y: f.y, tile: f.tile, name: f.name,
             how: f.how, group: f.group, source: f.source, status, state, note: f.note, order: f.order,
             index: f.index, kind: f.kind, contents: f.contents});
      }
      // buried moonstones
      for (let v = 0; v < data.virtues.length; v++) {
        const st = this.stone(v);
        if (st.carried) continue;
        let m;
        if (st.location === c.OUTSIDE) {
          if (data.worldNames[String(st.z)] === undefined) continue;
          m = g.surface(st.z);
        } else if (st.location >= 1 && st.location <= 32) {
          m = new MapId(st.location, st.floor);
        } else {
          continue;
        }
        add({key: `moonstone ${v}`, map: m, x: st.x, y: st.y, tile: MOONSTONE, name: `the Moonstone of ${data.virtues[v]}`,
             how: 'S)earch to dig it up, then G)et it', group: 'quest', source: 'moonstone',
             note: 'Buried, a moongate rises here at night.', kind: 'The Moonstones'});
      }
      // things lying on the surfaces
      for (const z of [c.BRITANNIA, c.UNDERWORLD]) {
        for (const t of this.things(z)) {
          const lying = data.lying[String(t.tile)];
          if (!lying) continue;
          let [name, group, kind] = lying;
          let how = 'G)et it', contents = null;
          if (t.tile === CHEST) {
            const level = t.raw[5];
            if (level & c.CHEST_TRAP) name = 'a trapped chest';
            how = 'O)pen it, then G)et what is in it';
            contents = data.chests.level[level & (c.CHEST_TRAP - 1)];
          }
          add({key: `lying ${z} ${t.slot}`, map: g.surface(z), x: t.x, y: t.y, tile: t.tile, name, how, group,
               source: 'lying', note: `A thing lying there: slot ${t.slot} of the object table.`, kind, contents});
        }
      }
      // the dungeons' chests, and those opened but not yet emptied
      const per = c.DUNGEON_W * c.DUNGEON_W;
      for (let loc = c.FIRST_DUNGEON; loc <= c.DOOM; loc++) {
        const levels = this.dungeonLevels(loc);
        if (!levels) continue;
        levels.forEach((v, i) => {
          const hi = v & 0xF0;
          if (hi !== 0x40 && hi !== c.OPEN_CHEST) return;
          const z = Math.floor(i / per), sq = i % per;
          const x = sq % c.DUNGEON_W, y = Math.floor(sq / c.DUNGEON_W);
          let name, how, note;
          if (hi === c.OPEN_CHEST) {
            name = 'an open chest';
            how = 'stand on it and G)et what is in it';
            note = 'Opened, not yet emptied. Back closed each time the party comes in.';
          } else {
            name = (v & 0xF7) === 0x40 ? 'a chest' : 'a trapped chest';
            how = 'stand on it, O)pen it, then G)et what is in it';
            note = 'S)earch there first looks for a trap. Back each time the party comes in (the dungeon is as ' +
                   'DUNGEON.DAT has it again).';
          }
          add({key: `dungeon ${loc} ${z} ${x} ${y}`, map: new MapId(loc, z), x, y, tile: CHEST, name, how,
               group: 'other', source: 'dungeon', note, kind: 'Chests', contents: data.chests.dungeon[z]});
        });
      }
      return out;
    }
  }

  /* What the finds on one square say together: here, later or gone (the map's mark). */
  function squareStatus(found) {
    const statuses = new Set(found.map(f => f.status));
    return statuses.has(HERE) ? HERE : (statuses.has(LATER) ? LATER : GONE);
  }

  return {Game, Save, MapId, HERE, LATER, GONE, fromBase64, hex, ordinal, capitalise, the, compareKeys,
          squareStatus, labelPad, labelLayout};
}));
