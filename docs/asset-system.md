# Asset System, Materials, Templates & Personal Library

## 1. Separation Between Master Definitions, Files & Scene Instances

| Entity | Table | Scope | Mutability Rule |
| --- | --- | --- | --- |
| **Raw Binary Artifact** | `assets` + `representations` | Project-scoped | Immutable binary blob keys (`storage_key`) + checksum; regenerated edits create new versions for instant Undo/Redo. |
| **Master Asset Definition** | `asset_definitions` | Global built-in or Private User (`owner_id`) | Versioned reusable asset metadata (`slug`, `category_id`, `default_dimensions`, `parameter_schema`, `material_slots`, `lod_keys`). |
| **Scene Object Instance** | `scene_nodes` | Scene-scoped | References `asset_definition_id` while storing isolated `transform`, `parametric_config`, and `material_overrides`. |

## 2. Built-In 3D Elements Library (`library_catalog.py` & `real_world_models.py`)

Paginated (`page`, `page_size`), searchable (`q`), filterable (`category`, `subcategory`, `asset_type`, `favorites`, `recent`, `popular`, `new`), and pre-rendered with isometric SVG thumbnails and `high`/`medium`/`low` `.glb` LOD variants across **10 categories**:

1. **Shapes** (`shapes`): Cube, Cuboid, Sphere, Cylinder, Cone, Torus, Plane, Pyramid, Triangular Prism, Rectangular Prism, Capsule, Wedge Ramp, Custom Polygon Extrusion.
2. **Architecture** (`architecture`): Exterior Wall, Interior Partition Wall, Floor Slab, Stepped Roof Section, Door Frame & Leaf, Window Frame, Structural Column, Steel I-Beam, Staircase, Guard Railing, Sliding Glass Door, Arched/Grid Window, Acoustic Slat Panel, Cedar Fence.
3. **Furniture** (`furniture`): Living room (Sofa, Armchair, Coffee Table, TV Console, Rug, Cabinet), Dining/Kitchen (Chair, Dining Chair, Dining Table, Cabinets, Sink), Bedroom (Double/Single Bed, Wardrobe, Nightstand, Vanity), Office (Desk, Office Chair, Bookshelf, Filing Cabinet), Outdoor Bench.
4. **Household** (`household`): Floor Lamp, Refrigerator, Built-In Oven, Stove Range, Fan, TV, Computer Monitor, Microwave, Toilet, Bathtub, Glass Shower, Washbasin.
5. **Machines** (`machines`): Spur Gear, Flanged Pipe, Safety Frame, Electric Motor, Exhaust Fan, CNC Industrial Unit.
6. **Vehicles** (`vehicles`): Compact Sedan, Utility Truck, Bicycle, Delivery Drone.
7. **Nature** (`nature`): Oak Tree, Pine Tree, Bush, Decorative Rock, Potted Houseplant.
8. **People** (`people`): Standing Figure, Seated Figure, Scale Silhoutte (`1.75 m` reference).
9. **Construction** (`construction`): Wood Plank, Brick Stack, Crate, Pallet, Concrete Jersey Barrier, Steel Scaffolding.
10. **Lighting & Props** (`lighting`): Ceiling Pendant Light, Wall Sconce, Street Light Pole.

## 3. PBR Material Library (`material_library.py`)

Provides procedural/PBR materials across **7 categories** (`construction`, `wood`, `metal`, `glass`, `fabrics`, `natural`, `colors`) with dynamically generated PNG maps (`albedo`, `normal`, `roughness`, `ao`):
- Per-slot material binding (`slotOverrides`) or whole-object application.
- Editable base hex color, roughness (`0.02–1.0`), metallic (`0.0–1.0`), opacity (`0.05–1.0`), emissive glow, UV scale/repeat/offset/rotation (`deg`), and wrapping modes (`repeat`, `mirrored`, `clamp`).
- Project-scoped saved color palettes (`project_palettes`).

## 4. 3D Templates & Design Kits (`template_catalog.py`)

- **26 built-in templates** across Architecture, Interior Design, Construction, Outdoor, Showcase/Studio, and Basic Scenes.
- All templates instantiate genuine editable `scene_nodes` (preserving parametric walls, openings, doors, furniture, materials, and groups).
- Safety preflight checks warn or wrap insertions when adding templates into populated scenes (`insert` vs `create-project`).
- Users can save any active scene, group, or selection as a private personal template (`My Templates`).

## 5. Personal Library ("My Assets") & Custom Import (`personal_assets.py`)

- **Private Ownership**: Every uploaded model or saved scene assembly stored with `source_kind='user'` and `is_public=false` is readable, editable, instantiable, and deletable strictly by its `owner_id`.
- **Folders**: Create, rename, and delete `UserAssetFolderModel` folders (deleting a folder cleanly unfiles contained assets without deleting them).
- **Save Scene Selection as Asset**: Single parametric nodes retain `sourceSlug`, `parameter_schema`, and `parametric_config` so future instances remain parametrically editable across projects; multi-node/group selections combine child parts & transforms into a reusable `.glb`.

