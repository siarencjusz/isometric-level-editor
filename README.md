# isometric-level-editor

A small, single-purpose, browser-based editor for **isometric levels** (64×32 diamond tiles,
flat floor). It is used by a Ren'Py minigame, which lives in a separate project. The editor
writes plain JSON files that the game loads with `renpy/isolevel.py`.

![demo level](docs/preview.png)

- No dependencies: Python 3.10+ stdlib server, plus vanilla JS with no build step.
- Levels are JSON, with each layer stored as rows of characters, so a git diff shows the map.
- Tiles, edge walls, doors, and entities (start, stop, waypoints, keys, flags).

## Quick start

```bash
./start.sh                              # uses example/assets and example/levels, opens the browser
python -m unittest discover tests       # check level files and the loader
```

To use it with your game, point the server at folders inside the Ren'Py project, so saving
writes straight to where the game reads:

```bash
./start.sh --assets ../my-game/game/levels --levels ../my-game/game/levels
```

### Controls

| Input | Action |
|---|---|
| Left click / drag | Paint the selected asset · place / select / drag an entity |
| Right click / drag | Erase · delete an entity |
| Middle drag / Space + drag | Pan (mouse wheel scrolls, Shift+wheel scrolls sideways) |
| `1`–`9` | Switch layer |
| `Del` | Delete the selected entity |
| `Ctrl+S` | Save |

## Concepts

### Grid and projection

Tile `(x, y)`: `x` grows down-right on screen and `y` grows down-left. Tile `(0, 0)` is the top
corner of the map. Screen position of a tile's **centre**:

```
sx = ox + (x - y) * 32
sy = oy + (x + y) * 16 + 16        # (ox, oy) = top vertex of tile (0, 0)
```

`isolevel.to_screen()` and `isolevel.from_screen()` implement this.

### Layers

Layers are declared in the asset manifest, in drawing order:

| Kind | Example | Meaning |
|---|---|---|
| ground (first layer) | `floor` | Drawn flat, under everything else. |
| edge | `walls_ne`, `walls_nw` | The asset sits on a tile **edge**, between two tiles. |
| tile | `objects` | The asset stands on the tile and is depth-sorted. |

**Edge walls.** Each tile owns its two *back* edges:

```
          /\
   nw -> /  \ <- ne        ne edge: between (x, y-1) and (x, y)
         \  /              nw edge: between (x-1, y) and (x, y)
          \/
```

That's why every wall type comes in an `_ne` and an `_nw` variant. A corner is a tile with walls
on both edges. To wall in the far (front) sides of a room, put the walls on the back edges of the
row or column just outside the room. This means a level that needs front walls should keep a
one-tile border.

### Doors

A door is an edge asset with `states` (the first state is the default) and the tag `door`. The
level only stores where the door is. Whether it's open is game state:
`level.can_step(..., open_doors={("walls_ne", 4, 1)})`. Use the editor's **doors open** checkbox
to preview the other state.

### Entities

Entities are things with properties: `start`, `stop`, `waypoint`, `key`, `flag`. The types and
their default props are declared in the manifest, so you can add your own. In the editor you can
change any prop or add new ones. Options per type:

- `unique: true`: only one per level (placing it again moves it).
- `auto_increment: "order"`: each new waypoint gets the next number.

## Asset manifest: `assets.json`

```jsonc
{
  "format": 1,
  "tile": [64, 32],
  "layers": [
    { "name": "floor" },
    { "name": "walls_nw", "edge": "nw" },
    { "name": "walls_ne", "edge": "ne" },
    { "name": "objects" }
  ],
  "sheets": {
    "walls": { "file": "walls.png", "grid": [64, 96] }     // sheet cut into 64x96 frames
  },
  "assets": {
    "brick_wall_ne": { "layer": "walls_ne", "sheet": "walls", "cell": [0, 0], "tags": ["blocking"] },
    "crate":   { "layer": "objects", "sheet": "props", "rect": [64, 0, 64, 96] },   // explicit x,y,w,h
    "pillar":  { "layer": "objects", "file": "pillar.png", "anchor": [32, 96] },     // standalone image
    "door_ne": { "layer": "walls_ne", "sheet": "walls", "tags": ["door"],
                 "states": { "closed": { "cell": [0, 1] }, "open": { "cell": [1, 1] } } }
  },
  "entities": {
    "waypoint": { "color": "#1565c0", "label": "W", "props": { "order": 1 }, "auto_increment": "order" }
  }
}
```

**Frame source:** give one of `file` (whole image), `sheet` + `cell` (column, row in the sheet's
`grid`), or `sheet` + `rect` (pixel rectangle). Each state in `states` may override any of these.

**Anchor:** the pixel of the frame that sits on the **tile centre**. The default is
`[w/2, h-16]`, meaning the tile occupies the bottom 64×32 of the frame and the sprite extends
upward. That's how sprites larger than one tile (walls, pillars, trees) work. Draw edge-wall
sprites with that same tile box at the bottom, along the tile's back edge.

**Tags:** free-form. The loader understands `blocking` and `door`.

## Level format: `levels/<name>.json`

```json
{
  "format": 1,
  "name": "demo",
  "size": [10, 8],
  "legend": { "b": "brick_wall_ne", "c": "crate", "p": "planks" },
  "layers": {
    "floor":    ["pppp", "pppp"],
    "walls_ne": [".bb.", "...."],
    "objects":  ["..c.", "...."]
  },
  "entities": [
    {"type": "start", "x": 2, "y": 2},
    {"type": "waypoint", "x": 5, "y": 3, "order": 1, "wait": 0}
  ]
}
```

- `"."` always means empty. The `legend` is shared by all layers and maps one character to one
  asset id. The editor picks characters itself (preferring the asset's first letter) and keeps
  them stable across saves.
- Each layer has `size[1]` rows of `size[0]` characters, and row index = `y`.
- Entity props sit flat next to `type`, `x`, `y`.
- The editor saves in a canonical layout with one row per line. A test checks that files stay in
  that layout.
- If you avoid `true`, `false` and `null`, the file is also a valid Python literal.

### Why JSON with string rows?

We compared Python constants, YAML, JSON with nested arrays, and JSON with string rows. String
rows give readable diffs and hand-editable maps, and both sides read them with built-in tools
(`json` ships with Ren'Py, while YAML would need PyYAML bundled into the game). Python constants
would force the editor to parse Python.

## Using it in Ren'Py

Copy `renpy/isolevel.py` into `game/`. Then:

```renpy
init python:
    import isolevel
    ASSETS = isolevel.load_manifest("levels/assets.json")

label cellar_minigame:
    $ level = isolevel.load_level("levels/demo.json")
    $ start = level.find("start")
    # draw: for each layer, for x, y, asset in level.cells(layer):
    #   file, rect, anchor = ASSETS.frame(asset)   # rect -> Crop(rect, file)
    #   pos = isolevel.to_screen(x, y, origin=(ox, oy)) - anchor
    # move: level.can_step(ASSETS, x, y, nx, ny, open_doors=opened)
```

Asset file paths in the manifest are relative to the manifest's folder. Keep the PNGs next to
`assets.json` inside `game/`, or prefix the paths when you build displayables.

## Repository layout

```
editor/server.py          stdlib HTTP server: serves UI, assets, reads/writes levels
editor/static/            index.html, editor.js, style.css
renpy/isolevel.py         loader + movement helpers for the game (copy into game/)
example/assets/           sample manifest + generated placeholder sprite sheets
example/levels/demo.json  sample level
tools/make_sample_assets.py   regenerates the placeholder PNGs
tools/render_level.py     renders a level to PNG without a browser
tests/                    python -m unittest discover tests
```

## License

[MIT](LICENSE)
