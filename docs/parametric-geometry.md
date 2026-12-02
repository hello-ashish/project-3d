# Parametric Geometry & Construction Generators

All geometric primitives and parametric building modules produce real browser-native glTF 2.0 (`.glb`) binary geometry with vertex `POSITION`, `NORMAL`, `TEXCOORD_0`, and named material slots.

## 1. Generator Pipeline

```text
parametric_config JSON  --->  validate_and_normalize_parameters()  --->  build_library_asset_glb()  --->  Immutable Asset + Representation (.glb)
```

- Editing a node parameter (`PATCH /api/v1/projects/{id}/scene/nodes/{node_id}/parameters`) **never destroys prior geometry**: a new `RepresentationModel` + `AssetModel` is written cleanly and linked into the `edit_operations` Undo/Redo stack.
- Invalid parameter values (e.g., negative dimensions, zero thickness, out-of-bounds opening offsets) return `422 VALIDATION_ERROR` cleanly without altering the active scene node.

## 2. Basic Geometric Primitives (`parametric_engine.py`)

| Slug | Parameters Supported |
| --- | --- |
| `shape.cube` | `width`, `height`, `depth`, `segments`, `bevel` |
| `shape.cuboid` | `width`, `height`, `depth`, `segments` |
| `shape.sphere` | `radius`, `widthSegments`, `heightSegments` |
| `shape.cylinder` | `radiusTop`, `radiusBottom`, `height`, `radialSegments`, `openEnded` |
| `shape.cone` | `radius`, `height`, `radialSegments`, `openEnded` |
| `shape.torus` | `majorRadius`, `minorRadius`, `radialSegments`, `tubularSegments` |
| `shape.plane` | `width`, `depth`, `widthSegments`, `depthSegments` |
| `shape.pyramid` | `baseWidth`, `baseDepth`, `height`, `sides` |
| `shape.prism` | `width`, `height`, `depth` |
| `shape.rect_prism` | `width`, `height`, `depth` |
| `shape.capsule` | `radius`, `height`, `radialSegments`, `capSegments` |
| `shape.wedge` | `width`, `height`, `depth` |
| `shape.polygon_extrusion` | `sides`, `radius`, `height` |

## 3. Parametric Architectural Components & Wall Openings

| Slug | Key Parameters & Capability |
| --- | --- |
| `arch.wall`, `arch.interior_wall` | `length`, `height`, `thickness`, `material`, plus dynamic `openings[]` array (`window` / `door` width, height, `xOffset`, `sillHeight`, `panes`). Wall mesh strips are subdivided around every opening so real see-through apertures + frames + glazing are built cleanly. |
| `arch.floor` | `length`, `width`, `thickness`, slab finish |
| `arch.roof` | `length`, `width`, `height`, `overhang`, `roofStyle` (`flat` / `gable`) |
| `arch.door` | `width`, `height`, `thickness`, `frameWidth`, handle placement, variants |
| `arch.window` | `width`, `height`, `thickness`, `mullions`, `glass` slot |
| `arch.column` | `radius` / `width`, `height`, plinth & capital proportions |
| `arch.beam` | `length`, `height`, `width` |
| `arch.stairs` | `width`, `height`, `depth`, `steps`, stringer & tread regeneration |
| `arch.railing` | `length`, `height`, `thickness`, stanchion spacing |

## 4. Mesh Post-Processing & LODs (`model_lod_builder.py` & `mesh_texturing.py`)

- Every catalog asset pre-generates or on-demand builds `high`, `medium`, and `low` LOD `.glb` variants.
- UV projections (`cuboid` box projection / cylindrical projection / flat unwrap) generate valid `TEXCOORD_0` attributes so PBR maps render without distortion on both parametric primitives and custom-imported meshes.

