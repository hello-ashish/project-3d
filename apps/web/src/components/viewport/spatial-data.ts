import * as THREE from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";

/**
 * Browser memory safety cap per point-cloud chunk.
 * Future phases can stream multiple SpatialRenderChunk LODs/octree nodes.
 */
export const MAX_BROWSER_POINT_BUDGET = 1_500_000;

export interface SpatialChunkBounds {
  min: [number, number, number];
  max: [number, number, number];
}

export interface SpatialRenderChunk {
  chunkId: string;
  lodLevel: number;
  bounds: SpatialChunkBounds;
  pointCount: number;
}

export interface LoadedPlyResult {
  geometry: THREE.BufferGeometry;
  rgbColors: Float32Array;
  confidenceColors: Float32Array;
  hasConfidenceScalar: boolean;
  totalVertices: number;
  renderedVertices: number;
  triangleCount: number;
  downsampledByBudget: boolean;
}

function mapConfidenceColor(t: number): [number, number, number] {
  // Viridis-like perceptual gradient: low (crimson/amber) -> mid (cyan) -> high (emerald)
  const clamped = Math.max(0, Math.min(1, t));
  if (clamped < 0.5) {
    const u = clamped * 2.0;
    return [0.92 * (1 - u) + 0.22 * u, 0.27 * (1 - u) + 0.74 * u, 0.27 * (1 - u) + 0.97 * u];
  }
  const u = (clamped - 0.5) * 2.0;
  return [0.22 * (1 - u) + 0.06 * u, 0.74 * (1 - u) + 0.73 * u, 0.97 * (1 - u) + 0.51 * u];
}

function parseBinaryType(typeName: string): { size: number; read: (dv: DataView, off: number) => number } {
  switch (typeName) {
    case "char":
    case "int8":
      return { size: 1, read: (dv, o) => dv.getInt8(o) };
    case "uchar":
    case "uint8":
      return { size: 1, read: (dv, o) => dv.getUint8(o) };
    case "short":
    case "int16":
      return { size: 2, read: (dv, o) => dv.getInt16(o, true) };
    case "ushort":
    case "uint16":
      return { size: 2, read: (dv, o) => dv.getUint16(o, true) };
    case "int":
    case "int32":
      return { size: 4, read: (dv, o) => dv.getInt32(o, true) };
    case "uint":
    case "uint32":
      return { size: 4, read: (dv, o) => dv.getUint32(o, true) };
    case "double":
    case "float64":
      return { size: 8, read: (dv, o) => dv.getFloat64(o, true) };
    case "float":
    case "float32":
    default:
      return { size: 4, read: (dv, o) => dv.getFloat32(o, true) };
  }
}

export async function loadPlyGeometryWithBudget(
  url: string,
  signal?: AbortSignal,
  maxPointsBudget: number = MAX_BROWSER_POINT_BUDGET
): Promise<LoadedPlyResult> {
  const res = await fetch(url, { credentials: "include", signal });
  if (!res.ok) {
    throw new Error(`Failed to fetch PLY asset (${res.status})`);
  }
  const buffer = await res.arrayBuffer();
  const bytes = new Uint8Array(buffer);

  // Locate end_header
  const marker = new TextEncoder().encode("end_header");
  let headerEnd = -1;
  let bodyStart = -1;
  const searchLimit = Math.min(bytes.length, 64 * 1024);

  for (let i = 0; i <= searchLimit - marker.length; i += 1) {
    let match = true;
    for (let j = 0; j < marker.length; j += 1) {
      if (bytes[i + j] !== marker[j]) {
        match = false;
        break;
      }
    }
    if (match) {
      headerEnd = i;
      let cursor = i + marker.length;
      if (bytes[cursor] === 13 && bytes[cursor + 1] === 10) cursor += 2;
      else if (bytes[cursor] === 10) cursor += 1;
      bodyStart = cursor;
      break;
    }
  }

  if (headerEnd === -1 || bodyStart === -1) {
    throw new Error("Invalid PLY header: missing end_header.");
  }

  const headerText = new TextDecoder("ascii").decode(bytes.subarray(0, headerEnd));
  const lines = headerText.split(/\r?\n/);

  let format: "ascii" | "binary_little_endian" = "ascii";
  let vertexCount = 0;
  let faceCount = 0;
  let currentElement = "";
  const vertexProps: Array<{ name: string; type: string }> = [];
  let faceCountType = "uchar";
  let faceIndexType = "int";

  for (const rawLine of lines) {
    const parts = rawLine.trim().split(/\s+/);
    if (parts.length === 0 || !parts[0]) continue;
    if (parts[0] === "format") {
      if (parts[1] === "binary_little_endian") format = "binary_little_endian";
      else if (parts[1] === "ascii") format = "ascii";
      else throw new Error(`Unsupported PLY format: ${parts[1]}`);
    } else if (parts[0] === "element") {
      currentElement = parts[1];
      if (currentElement === "vertex") vertexCount = Number.parseInt(parts[2], 10) || 0;
      if (currentElement === "face") faceCount = Number.parseInt(parts[2], 10) || 0;
    } else if (parts[0] === "property") {
      if (currentElement === "vertex" && parts.length >= 3) {
        vertexProps.push({ type: parts[1], name: parts[2] });
      } else if (currentElement === "face" && parts[1] === "list" && parts.length >= 5) {
        faceCountType = parts[2];
        faceIndexType = parts[3];
      }
    }
  }

  if (vertexCount <= 0) {
    throw new Error("PLY contains 0 vertices.");
  }

  const ix = vertexProps.findIndex((p) => p.name === "x");
  const iy = vertexProps.findIndex((p) => p.name === "y");
  const iz = vertexProps.findIndex((p) => p.name === "z");
  if (ix === -1 || iy === -1 || iz === -1) {
    throw new Error("PLY vertex element is missing x/y/z coordinates.");
  }

  const inx = vertexProps.findIndex((p) => p.name === "nx");
  const iny = vertexProps.findIndex((p) => p.name === "ny");
  const inz = vertexProps.findIndex((p) => p.name === "nz");
  const hasNormals = inx !== -1 && iny !== -1 && inz !== -1;

  const ir = vertexProps.findIndex((p) => p.name === "red" || p.name === "r");
  const ig = vertexProps.findIndex((p) => p.name === "green" || p.name === "g");
  const ib = vertexProps.findIndex((p) => p.name === "blue" || p.name === "b");
  const hasColors = ir !== -1 && ig !== -1 && ib !== -1;

  const ic = vertexProps.findIndex((p) =>
    ["confidence", "scalar_confidence", "quality"].includes(p.name)
  );
  const hasConfidenceScalar = ic !== -1;

  // If mesh has faces, do not stride-sample vertices because face indices reference all vertices
  const stride =
    faceCount === 0 && vertexCount > maxPointsBudget
      ? Math.ceil(vertexCount / maxPointsBudget)
      : 1;
  const renderedVertices = Math.ceil(vertexCount / stride);

  const positions = new Float32Array(renderedVertices * 3);
  const rgbColors = new Float32Array(renderedVertices * 3);
  const normals = hasNormals ? new Float32Array(renderedVertices * 3) : null;
  const scalars = hasConfidenceScalar ? new Float32Array(renderedVertices) : null;
  const indices: number[] = [];

  if (format === "ascii") {
    const bodyText = new TextDecoder("ascii").decode(bytes.subarray(bodyStart));
    const bodyLines = bodyText.split(/\r?\n/);
    let outIdx = 0;
    for (let i = 0; i < vertexCount && i < bodyLines.length; i += stride) {
      const tokens = bodyLines[i].trim().split(/\s+/);
      if (tokens.length < vertexProps.length) continue;
      positions[outIdx * 3] = Number.parseFloat(tokens[ix]);
      positions[outIdx * 3 + 1] = Number.parseFloat(tokens[iy]);
      positions[outIdx * 3 + 2] = Number.parseFloat(tokens[iz]);
      if (hasNormals && normals) {
        normals[outIdx * 3] = Number.parseFloat(tokens[inx]);
        normals[outIdx * 3 + 1] = Number.parseFloat(tokens[iny]);
        normals[outIdx * 3 + 2] = Number.parseFloat(tokens[inz]);
      }
      if (hasColors) {
        rgbColors[outIdx * 3] = Number.parseFloat(tokens[ir]) / 255.0;
        rgbColors[outIdx * 3 + 1] = Number.parseFloat(tokens[ig]) / 255.0;
        rgbColors[outIdx * 3 + 2] = Number.parseFloat(tokens[ib]) / 255.0;
      } else {
        rgbColors[outIdx * 3] = 0.22;
        rgbColors[outIdx * 3 + 1] = 0.74;
        rgbColors[outIdx * 3 + 2] = 0.97;
      }
      if (hasConfidenceScalar && scalars) {
        scalars[outIdx] = Number.parseFloat(tokens[ic]);
      }
      outIdx += 1;
    }

    if (faceCount > 0) {
      for (let f = 0; f < faceCount; f += 1) {
        const line = bodyLines[vertexCount + f];
        if (!line) break;
        const tokens = line.trim().split(/\s+/);
        const n = Number.parseInt(tokens[0], 10);
        if (n === 3 && tokens.length >= 4) {
          indices.push(
            Number.parseInt(tokens[1], 10),
            Number.parseInt(tokens[2], 10),
            Number.parseInt(tokens[3], 10)
          );
        } else if (n > 3 && tokens.length >= n + 1) {
          const v0 = Number.parseInt(tokens[1], 10);
          for (let k = 2; k < n; k += 1) {
            indices.push(
              v0,
              Number.parseInt(tokens[k], 10),
              Number.parseInt(tokens[k + 1], 10)
            );
          }
        }
      }
    }
  } else {
    const dv = new DataView(buffer, bodyStart);
    const readers = vertexProps.map((p) => parseBinaryType(p.type));
    const propOffsets: number[] = [];
    let vertexStrideBytes = 0;
    for (const r of readers) {
      propOffsets.push(vertexStrideBytes);
      vertexStrideBytes += r.size;
    }

    let outIdx = 0;
    for (let i = 0; i < vertexCount; i += stride) {
      const base = i * vertexStrideBytes;
      if (base + vertexStrideBytes > dv.byteLength) break;
      positions[outIdx * 3] = readers[ix].read(dv, base + propOffsets[ix]);
      positions[outIdx * 3 + 1] = readers[iy].read(dv, base + propOffsets[iy]);
      positions[outIdx * 3 + 2] = readers[iz].read(dv, base + propOffsets[iz]);

      if (hasNormals && normals) {
        normals[outIdx * 3] = readers[inx].read(dv, base + propOffsets[inx]);
        normals[outIdx * 3 + 1] = readers[iny].read(dv, base + propOffsets[iny]);
        normals[outIdx * 3 + 2] = readers[inz].read(dv, base + propOffsets[inz]);
      }

      if (hasColors) {
        const rVal = readers[ir].read(dv, base + propOffsets[ir]);
        const gVal = readers[ig].read(dv, base + propOffsets[ig]);
        const bVal = readers[ib].read(dv, base + propOffsets[ib]);
        const scaleColor = rVal > 1.0 || gVal > 1.0 || bVal > 1.0 ? 255.0 : 1.0;
        rgbColors[outIdx * 3] = rVal / scaleColor;
        rgbColors[outIdx * 3 + 1] = gVal / scaleColor;
        rgbColors[outIdx * 3 + 2] = bVal / scaleColor;
      } else {
        rgbColors[outIdx * 3] = 0.22;
        rgbColors[outIdx * 3 + 1] = 0.74;
        rgbColors[outIdx * 3 + 2] = 0.97;
      }

      if (hasConfidenceScalar && scalars) {
        scalars[outIdx] = readers[ic].read(dv, base + propOffsets[ic]);
      }
      outIdx += 1;
    }

    if (faceCount > 0) {
      let offset = vertexCount * vertexStrideBytes;
      const countReader = parseBinaryType(faceCountType);
      const indexReader = parseBinaryType(faceIndexType);

      for (let f = 0; f < faceCount; f += 1) {
        if (offset + countReader.size > dv.byteLength) break;
        const n = countReader.read(dv, offset);
        offset += countReader.size;
        if (offset + n * indexReader.size > dv.byteLength) break;
        const faceVerts: number[] = [];
        for (let k = 0; k < n; k += 1) {
          faceVerts.push(indexReader.read(dv, offset));
          offset += indexReader.size;
        }
        if (faceVerts.length === 3) {
          indices.push(faceVerts[0], faceVerts[1], faceVerts[2]);
        } else if (faceVerts.length > 3) {
          for (let k = 1; k < faceVerts.length - 1; k += 1) {
            indices.push(faceVerts[0], faceVerts[k], faceVerts[k + 1]);
          }
        }
      }
    }
  }

  // Build confidence/elevation visualization color buffer
  const confidenceColors = new Float32Array(renderedVertices * 3);
  let minVal = Infinity;
  let maxVal = -Infinity;
  for (let i = 0; i < renderedVertices; i += 1) {
    const v = hasConfidenceScalar && scalars ? scalars[i] : positions[i * 3 + 1];
    if (v < minVal) minVal = v;
    if (v > maxVal) maxVal = v;
  }
  const span = Math.max(1e-6, maxVal - minVal);
  for (let i = 0; i < renderedVertices; i += 1) {
    const v = hasConfidenceScalar && scalars ? scalars[i] : positions[i * 3 + 1];
    const [cr, cg, cb] = mapConfidenceColor((v - minVal) / span);
    confidenceColors[i * 3] = cr;
    confidenceColors[i * 3 + 1] = cg;
    confidenceColors[i * 3 + 2] = cb;
  }

  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.BufferAttribute(positions, 3));
  geometry.setAttribute(
    "color",
    new THREE.BufferAttribute(new Float32Array(rgbColors), 3)
  );
  if (normals) {
    geometry.setAttribute("normal", new THREE.BufferAttribute(normals, 3));
  }
  if (indices.length > 0) {
    geometry.setIndex(indices);
    if (!normals) {
      geometry.computeVertexNormals();
    }
  }
  geometry.computeBoundingBox();
  geometry.computeBoundingSphere();

  return {
    geometry,
    rgbColors,
    confidenceColors,
    hasConfidenceScalar,
    totalVertices: vertexCount,
    renderedVertices,
    triangleCount: Math.floor(indices.length / 3),
    downsampledByBudget: stride > 1,
  };
}

const MAX_GLB_CACHE_ENTRIES = 80;
const glbTemplateCache = new Map<string, Promise<THREE.Group>>();

function markTemplateTexturesShared(mat: THREE.Material): void {
  const m = mat as THREE.MeshStandardMaterial;
  const texFields = [m.map, m.normalMap, m.roughnessMap, m.aoMap, m.metalnessMap, m.emissiveMap];
  for (const t of texFields) {
    if (t) {
      t.userData.__starkSharedTexture = true;
    }
  }
}

function cloneGlbWithSharedGeometry(template: THREE.Group): THREE.Group {
  const cloned = template.clone(true);
  cloned.traverse((obj) => {
    const mesh = obj as THREE.Mesh;
    if (!mesh.isMesh) return;
    mesh.frustumCulled = true;
    if (mesh.geometry) {
      mesh.geometry.userData.__starkSharedGeometry = true;
    }
    if (Array.isArray(mesh.material)) {
      mesh.material = mesh.material.map((mt) => {
        if (!mt) return mt;
        markTemplateTexturesShared(mt);
        const instMat = mt.clone();
        instMat.name = mt.name;
        return instMat;
      });
    } else if (mesh.material) {
      markTemplateTexturesShared(mesh.material);
      const origName = mesh.material.name;
      mesh.material = mesh.material.clone();
      mesh.material.name = origName;
    }
  });
  return cloned;
}

export async function loadGlbModel(
  url: string,
  signal?: AbortSignal
): Promise<THREE.Group> {
  let templatePromise = glbTemplateCache.get(url);
  if (templatePromise) {
    // Refresh LRU order
    glbTemplateCache.delete(url);
    glbTemplateCache.set(url, templatePromise);
  } else {
    if (glbTemplateCache.size >= MAX_GLB_CACHE_ENTRIES) {
      const oldestKey = glbTemplateCache.keys().next().value;
      if (oldestKey) {
        const evicted = glbTemplateCache.get(oldestKey);
        glbTemplateCache.delete(oldestKey);
        void evicted?.then((grp) => {
          grp.traverse((o) => {
            const m = o as THREE.Mesh;
            if (m.geometry) {
              delete m.geometry.userData.__starkSharedGeometry;
              m.geometry.dispose();
            }
          });
        });
      }
    }

    templatePromise = (async () => {
      const res = await fetch(url, { credentials: "include" });
      if (!res.ok) {
        throw new Error(`Failed to fetch GLB asset (${res.status})`);
      }
      const arrayBuffer = await res.arrayBuffer();
      const loader = new GLTFLoader();
      const template = await new Promise<THREE.Group>((resolve, reject) => {
        loader.parse(
          arrayBuffer,
          "",
          (gltf) => resolve(gltf.scene),
          (err) => reject(err instanceof Error ? err : new Error("GLB parse failed"))
        );
      });
      template.traverse((obj) => {
        const m = obj as THREE.Mesh;
        if (!m.isMesh) return;
        if (m.geometry) m.geometry.userData.__starkSharedGeometry = true;
        const mats = Array.isArray(m.material) ? m.material : [m.material];
        for (const mt of mats) {
          if (mt) markTemplateTexturesShared(mt);
        }
      });
      return template;
    })().catch((err) => {
      glbTemplateCache.delete(url);
      throw err;
    });

    glbTemplateCache.set(url, templatePromise);
  }

  const template = await templatePromise;
  if (signal?.aborted) {
    throw new DOMException("Aborted", "AbortError");
  }
  return cloneGlbWithSharedGeometry(template);
}

export function disposeObject3DResources(root: THREE.Object3D): void {
  root.traverse((obj) => {
    const meshOrPoints = obj as THREE.Mesh | THREE.Points | THREE.LineSegments;
    if (meshOrPoints.geometry && !meshOrPoints.geometry.userData?.__starkSharedGeometry) {
      meshOrPoints.geometry.dispose();
    }
    if (meshOrPoints.material) {
      const mats = Array.isArray(meshOrPoints.material)
        ? meshOrPoints.material
        : [meshOrPoints.material];
      for (const mat of mats) {
        if (!mat) continue;
        const std = mat as THREE.MeshStandardMaterial;
        for (const tex of [std.map, std.normalMap, std.roughnessMap, std.aoMap, std.metalnessMap, std.emissiveMap]) {
          if (tex && !tex.userData?.__starkSharedTexture) {
            tex.dispose();
          }
        }
        mat.dispose();
      }
    }
  });
}

const liveSceneObjectMap = new Map<string, THREE.Object3D>();

/** Register or unregister a live Three.js Group/Object3D backing a scene node. */
export function registerLiveSceneObject(
  nodeId: string,
  obj: THREE.Object3D | null
): void {
  if (obj) {
    liveSceneObjectMap.set(nodeId, obj);
  } else {
    liveSceneObjectMap.delete(nodeId);
  }
}

/** Retrieve the currently mounted Three.js object for a scene node, if any. */
export function getLiveSceneObject(nodeId: string): THREE.Object3D | null {
  return liveSceneObjectMap.get(nodeId) ?? null;
}

/** Compute live world-space Box3 directly from the active Three.js scene graph. */
export function computeLiveWorldBox3(nodeId: string): THREE.Box3 | null {
  const obj = liveSceneObjectMap.get(nodeId);
  if (!obj) return null;
  obj.updateMatrixWorld(true);
  const box = new THREE.Box3().setFromObject(obj);
  return box.isEmpty() ? null : box;
}

/**
 * Computes parent-local translation placing the node flush onto surfaceY (default Y=0)
 * using live Three.js world-space geometry bounds rather than stale DB bounds.
 */
export function computeLiveFloorAlignedTranslation(params: {
  nodeId: string;
  currentTranslation: { x: number; y: number; z: number };
  fallbackBoundsMinY?: number | null;
  fallbackHeight: number;
  surfaceY?: number;
}): { x: number; y: number; z: number } {
  const {
    nodeId,
    currentTranslation,
    fallbackBoundsMinY,
    fallbackHeight,
    surfaceY = 0,
  } = params;
  const liveObj = liveSceneObjectMap.get(nodeId);
  const liveBox = computeLiveWorldBox3(nodeId);
  if (liveObj && liveBox) {
    const deltaWorldY = surfaceY - liveBox.min.y;
    if (liveObj.parent) {
      liveObj.parent.updateMatrixWorld(true);
      const worldPos = new THREE.Vector3();
      liveObj.getWorldPosition(worldPos);
      worldPos.y += deltaWorldY;
      const localPos = liveObj.parent.worldToLocal(worldPos);
      return {
        x: Number(localPos.x.toFixed(4)),
        y: Number(localPos.y.toFixed(4)),
        z: Number(localPos.z.toFixed(4)),
      };
    }
    return {
      x: Number(currentTranslation.x.toFixed(4)),
      y: Number((currentTranslation.y + deltaWorldY).toFixed(4)),
      z: Number(currentTranslation.z.toFixed(4)),
    };
  }
  const nextY =
    typeof fallbackBoundsMinY === "number" && Number.isFinite(fallbackBoundsMinY)
      ? Number((currentTranslation.y + (surfaceY - fallbackBoundsMinY)).toFixed(4))
      : Number((surfaceY + Math.max(0.02, fallbackHeight * 0.5)).toFixed(4));
  return {
    x: Number(currentTranslation.x.toFixed(4)),
    y: nextY,
    z: Number(currentTranslation.z.toFixed(4)),
  };
}
