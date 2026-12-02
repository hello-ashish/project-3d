/**
 * Core spatial and identifier primitives shared across STARK INTERFACE.
 *
 * Coordinate & Unit Baseline:
 * - Handedness: Right-handed Cartesian (X-right, Y-up, Z-forward/toward viewer per glTF 2.0)
 * - Linear Unit: meters (1.0 world unit = 1.0 m)
 * - Angular Unit: radians (Euler) or unit quaternions [x, y, z, w]
 */

export type UUID = string;
export type ISODateTime = string;

export type LengthUnit = "meter" | "centimeter" | "millimeter";
export type UpAxis = "Y" | "Z";
export type Handedness = "right" | "left";

export interface CoordinateConventionSpec {
  readonly handedness: Handedness;
  readonly upAxis: UpAxis;
  readonly forwardAxis: "-Z" | "+Z" | "+Y" | "-Y";
  readonly linearUnit: LengthUnit;
  readonly angularUnit: "radian";
  readonly quaternionOrder: "xyzw";
}

export const DEFAULT_COORDINATE_CONVENTION: CoordinateConventionSpec = {
  handedness: "right",
  upAxis: "Y",
  forwardAxis: "-Z",
  linearUnit: "meter",
  angularUnit: "radian",
  quaternionOrder: "xyzw",
} as const;

export interface Vector3 {
  x: number;
  y: number;
  z: number;
}

export interface Quaternion {
  x: number;
  y: number;
  z: number;
  w: number;
}

export interface Transform3D {
  /** Translation in world/parent units (meters by default). */
  translation: Vector3;
  /** Orientation as unit quaternion [x, y, z, w]. */
  rotation: Quaternion;
  /** Non-uniform scale factors along local axes. */
  scale: Vector3;
}

export interface BoundingBox3D {
  min: Vector3;
  max: Vector3;
}
