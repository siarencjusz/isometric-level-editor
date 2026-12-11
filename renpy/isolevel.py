"""Load levels made with isometric-level-editor.

Copy this file into your Ren'Py project's game/ folder, then:

    init python:
        import isolevel
        ASSETS = isolevel.load_manifest("levels/assets.json")
        CELLAR = isolevel.load_level("levels/demo.json")

Pure Python, no dependencies. Works inside Ren'Py (reads through
renpy.open_file, so archives work) and in plain Python for tests.
"""
import json

FORMAT = 1
EMPTY = "."


def _read_json(path):
    try:
        import renpy.exports as _renpy  # inside Ren'Py
        f = _renpy.open_file(path)
    except ImportError:
        f = open(path, "rb")
    with f:
        return json.load(f)


# ------------------------------------------------------------------ manifest

class Manifest(object):
    """The asset library: tile size, layers, sprite frames, entity types."""

    def __init__(self, data):
        if data.get("format") != FORMAT:
            raise ValueError("unsupported manifest format: %r" % data.get("format"))
        self.data = data
        self.tile_w, self.tile_h = data["tile"]
        self.layers = [l if isinstance(l, dict) else {"name": l} for l in data["layers"]]
        self.sheets = data.get("sheets", {})
        self.assets = data["assets"]
        self.entity_types = data.get("entities", {})

    def edge_of(self, layer):
        """'ne', 'nw' or None for tile layers."""
        for l in self.layers:
            if l["name"] == layer:
                return l.get("edge")
        return None

    def tags(self, asset_id):
        return set(self.assets.get(asset_id, {}).get("tags", ()))

    def states(self, asset_id):
        return list(self.assets[asset_id].get("states", {}))

    def frame(self, asset_id, state=None):
        """Return (file, rect, anchor).

        rect is (x, y, w, h) inside file, or None for a whole-image asset.
        anchor is the pixel of the frame that sits on the tile centre;
        None means the default (w/2, h - tile_h/2), resolved once w/h are known.
        In Ren'Py: Crop(rect, file) if rect else file.
        """
        a = dict(self.assets[asset_id])
        if "states" in a:
            names = list(a["states"])
            a.update(a["states"][state if state in a["states"] else names[0]])
        anchor = a.get("anchor")
        if "file" in a and "sheet" not in a:
            return a["file"], None, tuple(anchor) if anchor else None
        sheet = self.sheets[a["sheet"]]
        if "rect" in a:
            rect = tuple(a["rect"])
        else:
            fw, fh = sheet["grid"]
            rect = (a["cell"][0] * fw, a["cell"][1] * fh, fw, fh)
        if anchor is None:
            anchor = (rect[2] / 2.0, rect[3] - self.tile_h / 2.0)
        return sheet["file"], rect, tuple(anchor)


def load_manifest(path):
    return Manifest(_read_json(path))


# ------------------------------------------------------------------ level

class Level(object):
    """A decoded level: layers[name][y][x] is an asset id or None."""

    def __init__(self, data):
        if data.get("format") != FORMAT:
            raise ValueError("unsupported level format: %r" % data.get("format"))
        self.name = data["name"]
        self.width, self.height = data["size"]
        legend = data["legend"]
        self.layers = {}
        for name, rows in data["layers"].items():
            if len(rows) != self.height or any(len(r) != self.width for r in rows):
                raise ValueError("layer %r does not match size" % name)
            self.layers[name] = [[None if c == EMPTY else legend[c] for c in row] for row in rows]
        self.entities = [dict(e) for e in data.get("entities", [])]

    def in_bounds(self, x, y):
        return 0 <= x < self.width and 0 <= y < self.height

    def get(self, layer, x, y):
        if not self.in_bounds(x, y) or layer not in self.layers:
            return None
        return self.layers[layer][y][x]

    def cells(self, layer):
        """Yield (x, y, asset_id) for non-empty cells, back to front."""
        grid = self.layers.get(layer, [])
        for d in range(self.width + self.height - 1):
            for y in range(self.height):
                x = d - y
                if 0 <= x < self.width and grid[y][x]:
                    yield x, y, grid[y][x]

    def entities_of(self, type_):
        return [e for e in self.entities if e["type"] == type_]

    def find(self, type_):
        """First entity of a type, or None (handy for 'start')."""
        found = self.entities_of(type_)
        return found[0] if found else None

    def waypoints(self):
        return sorted(self.entities_of("waypoint"), key=lambda e: e.get("order", 0))

    # -- movement ---------------------------------------------------------
    def edge_between(self, x, y, nx, ny):
        """(layer_edge, ex, ey): which tile edge is crossed moving one step.

        Each tile owns its two back edges: 'ne' (towards y-1) and 'nw'
        (towards x-1). Returns None if the step is not to a neighbour.
        """
        dx, dy = nx - x, ny - y
        if (dx, dy) == (0, -1):
            return "ne", x, y
        if (dx, dy) == (0, 1):
            return "ne", nx, ny
        if (dx, dy) == (-1, 0):
            return "nw", x, y
        if (dx, dy) == (1, 0):
            return "nw", nx, ny
        return None

    def wall_between(self, manifest, x, y, nx, ny):
        """Asset id of the wall/door on the edge crossed by a step, or None."""
        crossed = self.edge_between(x, y, nx, ny)
        if crossed is None:
            return None
        edge, ex, ey = crossed
        for layer in self.layers:
            if manifest.edge_of(layer) == edge:
                asset = self.get(layer, ex, ey)
                if asset:
                    return asset
        return None

    def can_step(self, manifest, x, y, nx, ny, open_doors=()):
        """True if moving from (x, y) to the neighbour (nx, ny) is allowed.

        Blocked by: leaving the map, a 'blocking' asset on any tile layer of
        the target, or a wall on the crossed edge. A 'door' on the edge is
        passable when its edge key (layer, x, y) is in open_doors.
        """
        if not self.in_bounds(nx, ny):
            return False
        crossed = self.edge_between(x, y, nx, ny)
        if crossed is None:
            return False
        edge, ex, ey = crossed
        for layer in self.layers:
            le = manifest.edge_of(layer)
            if le == edge:
                asset = self.get(layer, ex, ey)
                if asset and "door" in manifest.tags(asset):
                    if (layer, ex, ey) not in open_doors:
                        return False
                elif asset and "blocking" in manifest.tags(asset):
                    return False
            elif le is None and "blocking" in manifest.tags(self.get(layer, nx, ny)):
                return False
        return True


def load_level(path):
    return Level(_read_json(path))


# ------------------------------------------------------------------ geometry

def to_screen(x, y, tile=(64, 32), origin=(0, 0)):
    """Screen position of the centre of tile (x, y).

    origin is where the top vertex of tile (0, 0) is drawn. Draw a sprite at
    to_screen(...) minus its anchor.
    """
    tw, th = tile
    return (origin[0] + (x - y) * tw / 2.0, origin[1] + (x + y) * th / 2.0 + th / 2.0)


def from_screen(sx, sy, tile=(64, 32), origin=(0, 0)):
    """Tile (x, y) under a screen point (may be out of bounds)."""
    tw, th = tile
    u = (sx - origin[0]) / (tw / 2.0)
    v = (sy - origin[1]) / (th / 2.0)
    import math
    return int(math.floor((u + v) / 2.0)), int(math.floor((v - u) / 2.0))
