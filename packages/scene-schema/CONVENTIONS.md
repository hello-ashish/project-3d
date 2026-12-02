# Scene Coordinate Conventions & Units

Every `Scene`, `SceneNode`, and `Representation` in **STARK INTERFACE** declares and adheres to an explicit coordinate convention (`CoordinateConventionSpec`) so imported captures, reconstructed fields, CAD assemblies, and viewport cameras align deterministically.

## Canonical World Space

| Property | Canonical Value | Notes |
| --- | --- | --- |
| **Handedness** | Right-handed | Cross product `+X × +Y = +Z` |
| **Up Axis** | `+Y` | Gravity points along `-Y` (`[0, -9.80665, 0] m/s²`) |
| **Forward Axis** | `-Z` | Camera looks down `-Z`; `+X` is right |
| **Linear Unit** | `meter` | `1.0` world unit = `1.0 m` |
| **Angular Unit** | `radian` | All angular parameters use radians |
| **Orientation** | Unit Quaternion `(x, y, z, w)` | Identity = `(0, 0, 0, 1)` |
| **Transform Order** | `T * R * S` | Scale, then Rotate, then Translate |

## Rationale & Interoperability

- **glTF 2.0 / Three.js / WebGPU**: Matches glTF 2.0 right-handed `+Y`-up metric conventions natively, avoiding runtime axis flips in the web viewport.
- **Z-up CAD / Photogrammetry Ingestion** (e.g., Blender, COLMAP, OpenUSD Z-up stages, LAS/LAZ): Assets originating in Z-up or centimeter/millimeter frames must record their native `CoordinateConventionSpec` on `Asset`/`Representation` metadata and apply an explicit deterministic frame transform (`-90°` around `+X` for Z-up → Y-up, plus linear scale factor) during normalization.
- **COLMAP / OpenCV Camera Frames**: COLMAP uses right-handed `+X` right, `+Y` down, `+Z` forward (`+Y` down). Converting to STARK canonical space requires rotating `180°` around `+X` (`y -> -y, z -> -z`).
