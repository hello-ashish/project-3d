import {
  DEFAULT_COORDINATE_CONVENTION,
  type CoordinateConventionSpec,
} from "@stark/shared-types";

/**
 * STARK INTERFACE canonical spatial coordinate system and units.
 *
 * - Right-handed Cartesian coordinate system
 * - +X: right, +Y: up, -Z: forward (matching glTF 2.0 / Three.js)
 * - 1.0 world unit = 1.0 meter
 * - Rotations stored as unit quaternions in [x, y, z, w] order
 */
export const STARK_COORDINATE_CONVENTION: CoordinateConventionSpec =
  DEFAULT_COORDINATE_CONVENTION;

export const METERS_PER_UNIT = 1.0 as const;
