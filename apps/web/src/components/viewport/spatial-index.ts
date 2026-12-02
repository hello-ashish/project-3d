import * as THREE from "three";

interface OctreeNode {
  bounds: THREE.Box3;
  indices: Uint32Array | null;
  children: OctreeNode[] | null;
}

const MAX_LEAF_POINTS = 1024;
const MAX_DEPTH = 8;

function pointInPolygon2D(
  px: number,
  py: number,
  poly: ReadonlyArray<readonly [number, number]>
): boolean {
  let inside = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const xi = poly[i][0];
    const yi = poly[i][1];
    const xj = poly[j][0];
    const yj = poly[j][1];
    const intersect =
      yi > py !== yj > py &&
      px < ((xj - xi) * (py - yi)) / (yj - yi + 1e-12) + xi;
    if (intersect) inside = !inside;
  }
  return inside;
}

export class SpatialOctreeIndex {
  private readonly positions: Float32Array;
  private readonly root: OctreeNode | null;
  public readonly pointCount: number;

  constructor(positions: Float32Array) {
    this.positions = positions;
    this.pointCount = Math.floor(positions.length / 3);
    if (this.pointCount === 0) {
      this.root = null;
      return;
    }

    const allIndices = new Uint32Array(this.pointCount);
    const rootBounds = new THREE.Box3();
    const tmp = new THREE.Vector3();

    for (let i = 0; i < this.pointCount; i += 1) {
      allIndices[i] = i;
      tmp.set(positions[i * 3], positions[i * 3 + 1], positions[i * 3 + 2]);
      rootBounds.expandByPoint(tmp);
    }

    this.root = this.buildNode(allIndices, rootBounds, 0);
  }

  private buildNode(
    indices: Uint32Array,
    bounds: THREE.Box3,
    depth: number
  ): OctreeNode {
    if (indices.length <= MAX_LEAF_POINTS || depth >= MAX_DEPTH) {
      return { bounds, indices, children: null };
    }

    const center = new THREE.Vector3();
    bounds.getCenter(center);

    const buckets: number[][] = [[], [], [], [], [], [], [], []];
    for (let i = 0; i < indices.length; i += 1) {
      const idx = indices[i];
      const px = this.positions[idx * 3];
      const py = this.positions[idx * 3 + 1];
      const pz = this.positions[idx * 3 + 2];
      const oct =
        (px >= center.x ? 1 : 0) |
        (py >= center.y ? 2 : 0) |
        (pz >= center.z ? 4 : 0);
      buckets[oct].push(idx);
    }

    const children: OctreeNode[] = [];
    for (let oct = 0; oct < 8; oct += 1) {
      const list = buckets[oct];
      if (list.length === 0) continue;

      const childMin = new THREE.Vector3(
        oct & 1 ? center.x : bounds.min.x,
        oct & 2 ? center.y : bounds.min.y,
        oct & 4 ? center.z : bounds.min.z
      );
      const childMax = new THREE.Vector3(
        oct & 1 ? bounds.max.x : center.x,
        oct & 2 ? bounds.max.y : center.y,
        oct & 4 ? bounds.max.z : center.z
      );
      children.push(
        this.buildNode(
          Uint32Array.from(list),
          new THREE.Box3(childMin, childMax),
          depth + 1
        )
      );
    }

    return { bounds, indices: null, children };
  }

  queryRay(
    rayLocal: THREE.Ray,
    maxDistanceToRay: number,
    hiddenMask?: Set<number>
  ): { index: number; point: [number, number, number] } | null {
    if (!this.root) return null;

    let bestIndex = -1;
    let bestRayDist = Infinity;
    const expanded = new THREE.Box3();
    const pt = new THREE.Vector3();
    const closestOnRay = new THREE.Vector3();
    const threshSq = maxDistanceToRay * maxDistanceToRay;

    const visit = (node: OctreeNode) => {
      expanded.copy(node.bounds).expandByScalar(maxDistanceToRay);
      if (!rayLocal.intersectsBox(expanded)) return;

      if (node.indices) {
        for (let i = 0; i < node.indices.length; i += 1) {
          const idx = node.indices[i];
          if (hiddenMask?.has(idx)) continue;
          pt.set(
            this.positions[idx * 3],
            this.positions[idx * 3 + 1],
            this.positions[idx * 3 + 2]
          );
          const distSq = rayLocal.distanceSqToPoint(pt);
          if (distSq <= threshSq) {
            rayLocal.closestPointToPoint(pt, closestOnRay);
            const t = closestOnRay.distanceTo(rayLocal.origin);
            if (t < bestRayDist) {
              bestRayDist = t;
              bestIndex = idx;
            }
          }
        }
        return;
      }

      if (node.children) {
        for (const child of node.children) visit(child);
      }
    };

    visit(this.root);
    if (bestIndex === -1) return null;
    return {
      index: bestIndex,
      point: [
        this.positions[bestIndex * 3],
        this.positions[bestIndex * 3 + 1],
        this.positions[bestIndex * 3 + 2],
      ],
    };
  }

  querySphere(
    centerLocal: THREE.Vector3,
    radius: number,
    hiddenMask?: Set<number>
  ): number[] {
    if (!this.root) return [];
    const results: number[] = [];
    const sphere = new THREE.Sphere(centerLocal, radius);
    const radiusSq = radius * radius;
    const pt = new THREE.Vector3();

    const visit = (node: OctreeNode) => {
      if (!sphere.intersectsBox(node.bounds)) return;
      if (node.indices) {
        for (let i = 0; i < node.indices.length; i += 1) {
          const idx = node.indices[i];
          if (hiddenMask?.has(idx)) continue;
          pt.set(
            this.positions[idx * 3],
            this.positions[idx * 3 + 1],
            this.positions[idx * 3 + 2]
          );
          if (pt.distanceToSquared(centerLocal) <= radiusSq) {
            results.push(idx);
          }
        }
        return;
      }
      if (node.children) {
        for (const child of node.children) visit(child);
      }
    };

    visit(this.root);
    return results;
  }

  private collectAll(node: OctreeNode, out: number[], hiddenMask?: Set<number>) {
    if (node.indices) {
      for (let i = 0; i < node.indices.length; i += 1) {
        const idx = node.indices[i];
        if (!hiddenMask?.has(idx)) out.push(idx);
      }
      return;
    }
    if (node.children) {
      for (const child of node.children) this.collectAll(child, out, hiddenMask);
    }
  }

  private projectBoxNdcBounds(
    box: THREE.Box3,
    mvp: THREE.Matrix4
  ): { minX: number; minY: number; maxX: number; maxY: number; anyInFront: boolean } {
    let minX = Infinity,
      minY = Infinity,
      maxX = -Infinity,
      maxY = -Infinity;
    let anyInFront = false;
    const corner = new THREE.Vector3();

    for (let ix = 0; ix < 2; ix += 1) {
      for (let iy = 0; iy < 2; iy += 1) {
        for (let iz = 0; iz < 2; iz += 1) {
          corner.set(
            ix ? box.max.x : box.min.x,
            iy ? box.max.y : box.min.y,
            iz ? box.max.z : box.min.z
          );
          corner.applyMatrix4(mvp);
          if (corner.z >= -1 && corner.z <= 1) anyInFront = true;
          if (corner.x < minX) minX = corner.x;
          if (corner.y < minY) minY = corner.y;
          if (corner.x > maxX) maxX = corner.x;
          if (corner.y > maxY) maxY = corner.y;
        }
      }
    }
    return { minX, minY, maxX, maxY, anyInFront };
  }

  queryScreenRect(
    minNdcX: number,
    minNdcY: number,
    maxNdcX: number,
    maxNdcY: number,
    worldMatrix: THREE.Matrix4,
    camera: THREE.Camera,
    hiddenMask?: Set<number>
  ): number[] {
    if (!this.root) return [];
    const mvp = new THREE.Matrix4()
      .multiplyMatrices(camera.projectionMatrix, camera.matrixWorldInverse)
      .multiply(worldMatrix);

    const results: number[] = [];
    const pt = new THREE.Vector3();

    const visit = (node: OctreeNode) => {
      const b = this.projectBoxNdcBounds(node.bounds, mvp);
      if (!b.anyInFront) return;
      if (b.maxX < minNdcX || b.minX > maxNdcX || b.maxY < minNdcY || b.minY > maxNdcY) {
        return; // Entire octant outside screen box
      }
      if (b.minX >= minNdcX && b.maxX <= maxNdcX && b.minY >= minNdcY && b.maxY <= maxNdcY) {
        this.collectAll(node, results, hiddenMask);
        return; // Entire octant inside screen box
      }

      if (node.indices) {
        for (let i = 0; i < node.indices.length; i += 1) {
          const idx = node.indices[i];
          if (hiddenMask?.has(idx)) continue;
          pt.set(
            this.positions[idx * 3],
            this.positions[idx * 3 + 1],
            this.positions[idx * 3 + 2]
          );
          pt.applyMatrix4(mvp);
          if (
            pt.z >= -1 &&
            pt.z <= 1 &&
            pt.x >= minNdcX &&
            pt.x <= maxNdcX &&
            pt.y >= minNdcY &&
            pt.y <= maxNdcY
          ) {
            results.push(idx);
          }
        }
        return;
      }

      if (node.children) {
        for (const child of node.children) visit(child);
      }
    };

    visit(this.root);
    return results;
  }

  queryScreenPolygon(
    polygonNdc: ReadonlyArray<readonly [number, number]>,
    worldMatrix: THREE.Matrix4,
    camera: THREE.Camera,
    hiddenMask?: Set<number>
  ): number[] {
    if (!this.root || polygonNdc.length < 3) return [];

    let minX = Infinity,
      minY = Infinity,
      maxX = -Infinity,
      maxY = -Infinity;
    for (const [x, y] of polygonNdc) {
      if (x < minX) minX = x;
      if (y < minY) minY = y;
      if (x > maxX) maxX = x;
      if (y > maxY) maxY = y;
    }

    const mvp = new THREE.Matrix4()
      .multiplyMatrices(camera.projectionMatrix, camera.matrixWorldInverse)
      .multiply(worldMatrix);

    const results: number[] = [];
    const pt = new THREE.Vector3();

    const visit = (node: OctreeNode) => {
      const b = this.projectBoxNdcBounds(node.bounds, mvp);
      if (!b.anyInFront) return;
      if (b.maxX < minX || b.minX > maxX || b.maxY < minY || b.minY > maxY) {
        return;
      }

      if (node.indices) {
        for (let i = 0; i < node.indices.length; i += 1) {
          const idx = node.indices[i];
          if (hiddenMask?.has(idx)) continue;
          pt.set(
            this.positions[idx * 3],
            this.positions[idx * 3 + 1],
            this.positions[idx * 3 + 2]
          );
          pt.applyMatrix4(mvp);
          if (
            pt.z >= -1 &&
            pt.z <= 1 &&
            pt.x >= minX &&
            pt.x <= maxX &&
            pt.y >= minY &&
            pt.y <= maxY &&
            pointInPolygon2D(pt.x, pt.y, polygonNdc)
          ) {
            results.push(idx);
          }
        }
        return;
      }

      if (node.children) {
        for (const child of node.children) visit(child);
      }
    };

    visit(this.root);
    return results;
  }
}
