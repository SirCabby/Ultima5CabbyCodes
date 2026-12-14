// The web page's reading of a save, for tests/test_web.py to check against the editor's (Python's).
//
// usage: node web_check.js DATA.json PROBE.json SAVED.GAM [SAVED.OOL]
//
// PROBE.json: {"maps": [[location, z, [[x, y], ...]], ...]}, the maps and squares to describe. Prints JSON: where the
// party is, the finds (in the order the save gives them, and in the list's order), where the places' names go on
// each surface at each zoom, the ways into and out of each place, and for each map probed what it shows (the party,
// the things, the buried moonstones, its picture, each square in words, and the ways from it and onto it).
'use strict';
const fs = require('fs');
const path = require('path');
const U5 = require(path.join(__dirname, '..', 'web', 'js', 'u5model.js'));

const [dataPath, probePath, gamPath, oolPath] = process.argv.slice(2);
const game = new U5.Game(JSON.parse(fs.readFileSync(dataPath, 'utf8')));
const probe = JSON.parse(fs.readFileSync(probePath, 'utf8'));
const save = game.readSave(fs.readFileSync(gamPath), oolPath ? fs.readFileSync(oolPath) : null);

const finds = save.finds();
// a way as both sides tell it (test_web.way_list)
const way = w => [[w.map.location, w.map.z], w.x, w.y, [w.to.location, w.to.z], w.tx, w.ty, w.how, w.rise, w.need,
                  w.state, game.wayText(w), game.arrivalText(w), game.leaves(w)];
const plain = f => Object.assign({}, f, {map: [f.map.location, f.map.z], contents: game.contents(f.contents)});
const pm = save.partyMap();
const out = {
  started: save.started(),
  where: save.where(),
  transport: game.transportName(save.transport),
  partyMap: [pm.location, pm.z],
  party: save.party().map(r => [r.name, r.className, r.level, r.hp, r.maxHp, r.statusName]),
  finds: finds.map(plain),
  order: game.sortFinds(finds).map(f => f.key),
  surfaces: {},
  labels: {},
  maps: [],
  ways: {},
};
for (let loc = 1; loc <= game.c.DOOM; loc++) out.ways[loc] = {in: save.waysIn(loc).map(way), out: save.waysOut(loc).map(way)};
// the places' names, laid out at every zoom with a measure both sides share (test_web.label_width)
const measure = (text, px) => text.length * px * 0.55;
for (const z of [game.c.BRITANNIA, game.c.UNDERWORLD]) {
  out.surfaces[z] = {
    places: save.places(z).map(p => [p.name, p.tile, p.x, p.y, p.note, p.location]),
    things: save.things(z).map(t => [t.slot, t.tile, t.x, t.y, t.kind]),
    table: save.table(z).file,
  };
  out.labels[z] = {};
  for (const zoom of Object.keys(game.data.labelPx)) {
    out.labels[z][zoom] = game.labelLayout(z, Number(zoom), measure).map(s => [s.label.name, s.x, s.y, s.w, s.h]);
  }
}
for (const [loc, z, squares] of probe.maps) {
  const m = new U5.MapId(loc, z);
  const pic = save.picture(m);
  out.maps.push({
    map: [loc, z],
    name: game.mapName(m),
    party: save.partyOn(m),
    things: save.mapThings(m),
    stones: save.buriedStones(m),
    picture: pic && game.isDungeon(loc) ? {
      tiles: Array.from(pic.tiles),
      tops: [...pic.tops].map(([k, v]) => [k, v]).sort(),
      badges: [...pic.badges].map(([k, v]) => [k, v]).sort(),
    } : (pic ? {size: pic.size} : null),
    describe: squares.map(([x, y]) => save.describeOn(m, x, y)),
    containers: squares.map(([x, y]) => save.container(m, x, y)),
    ways: save.ways(m).map(way),
    arrivals: save.arrivals(m).map(way),
  });
}
process.stdout.write(JSON.stringify(out));
