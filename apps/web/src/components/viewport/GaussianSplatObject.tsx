"use client";

import { memo, useEffect, useMemo, useState } from "react";
import * as THREE from "three";

import { getRepresentationContentUrl } from "@/lib/api";

interface ParsedSplatGeometry {
  geometry: THREE.BufferGeometry;
  count: number;
}

const C0 = 0.28209479177387814;

function sigmoid(x: number): number {
  return 1 / (1 + Math.exp(-Math.max(-15, Math.min(15, x))));
}

async function loadGaussianSplatGeometry(
  url: string,
  format: string,
  signal?: AbortSignal
): Promise<ParsedSplatGeometry> {
  const res = await fetch(url, { credentials: "include", signal });
  if (!res.ok) throw new Error(`Failed to fetch Gaussian splat (${res.status})`);
  const buf = await res.arrayBuffer();

  if (format.toLowerCase() === "splat") {
    const count = Math.floor(buf.byteLength / 32);
    const f32 = new Float32Array(buf);
    const u8 = new Uint8Array(buf);

    const pos = new Float32Array(count * 3);
    const col = new Float32Array(count * 3);
    const alpha = new Float32Array(count);
    const sizes = new Float32Array(count);

    for (let i = 0; i < count; i += 1) {
      const fBase = i * 8;
      const bBase = i * 32;
      pos[i * 3] = f32[fBase];
      pos[i * 3 + 1] = f32[fBase + 1];
      pos[i * 3 + 2] = f32[fBase + 2];

      const sMean = (f32[fBase + 3] + f32[fBase + 4] + f32[fBase + 5]) / 3;
      sizes[i] = Math.max(0.015, Math.min(0.45, sMean * 2.5));

      col[i * 3] = u8[bBase + 24] / 255;
      col[i * 3 + 1] = u8[bBase + 25] / 255;
      col[i * 3 + 2] = u8[bBase + 26] / 255;
      alpha[i] = u8[bBase + 27] / 255;
    }

    const geo = new THREE.BufferGeometry();
    geo.setAttribute("position", new THREE.BufferAttribute(pos, 3));
    geo.setAttribute("color", new THREE.BufferAttribute(col, 3));
    geo.setAttribute("aAlpha", new THREE.BufferAttribute(alpha, 1));
    geo.setAttribute("aSize", new THREE.BufferAttribute(sizes, 1));
    geo.computeBoundingBox();
    return { geometry: geo, count };
  }

  // Standard 3DGS PLY binary parser
  const bytes = new Uint8Array(buf);
  const marker = new TextEncoder().encode("end_header");
  let bodyStart = -1;
  let headerStr = "";
  for (let i = 0; i <= Math.min(bytes.length, 65536) - marker.length; i += 1) {
    let match = true;
    for (let j = 0; j < marker.length; j += 1) {
      if (bytes[i + j] !== marker[j]) {
        match = false;
        break;
      }
    }
    if (match) {
      let nl = i + marker.length;
      while (nl < bytes.length && bytes[nl] !== 10) nl += 1;
      bodyStart = nl + 1;
      headerStr = new TextDecoder().decode(bytes.subarray(0, i));
      break;
    }
  }
  if (bodyStart === -1) throw new Error("Missing PLY end_header");

  let count = 0;
  const props: Array<{ name: string; type: string }> = [];
  let inVertex = false;
  for (const line of headerStr.split(/\r?\n/)) {
    const trimmed = line.trim();
    if (trimmed.startsWith("element ")) {
      inVertex = trimmed.startsWith("element vertex ");
      if (inVertex) {
        count = Number.parseInt(trimmed.split(/\s+/)[2], 10) || 0;
      }
    } else if (inVertex && trimmed.startsWith("property ") && !trimmed.startsWith("property list")) {
      const parts = trimmed.split(/\s+/);
      if (parts.length >= 3) {
        props.push({ type: parts[1], name: parts[2] });
      }
    }
  }

  const readType = (t: string): { size: number; read: (d: DataView, off: number) => number } => {
    switch (t) {
      case "char":
      case "int8":
        return { size: 1, read: (d, o) => d.getInt8(o) };
      case "uchar":
      case "uint8":
        return { size: 1, read: (d, o) => d.getUint8(o) };
      case "short":
      case "int16":
        return { size: 2, read: (d, o) => d.getInt16(o, true) };
      case "ushort":
      case "uint16":
        return { size: 2, read: (d, o) => d.getUint16(o, true) };
      case "int":
      case "int32":
        return { size: 4, read: (d, o) => d.getInt32(o, true) };
      case "uint":
      case "uint32":
        return { size: 4, read: (d, o) => d.getUint32(o, true) };
      case "double":
      case "float64":
        return { size: 8, read: (d, o) => d.getFloat64(o, true) };
      default:
        return { size: 4, read: (d, o) => d.getFloat32(o, true) };
    }
  };

  const readers = props.map((p) => readType(p.type));
  const offsets: number[] = [];
  let strideBytes = 0;
  for (const r of readers) {
    offsets.push(strideBytes);
    strideBytes += r.size;
  }
  const dv = new DataView(buf, bodyStart);

  const idxOf = (name: string) => props.findIndex((p) => p.name === name);
  const ix = idxOf("x");
  const iy = idxOf("y");
  const iz = idxOf("z");
  const ir = idxOf("f_dc_0");
  const ig = idxOf("f_dc_1");
  const ib = idxOf("f_dc_2");
  const iop = idxOf("opacity");
  const is0 = idxOf("scale_0");
  const is1 = idxOf("scale_1");
  const is2 = idxOf("scale_2");
  const icr = idxOf("red");
  const icg = idxOf("green");
  const icb = idxOf("blue");

  const pos = new Float32Array(count * 3);
  const col = new Float32Array(count * 3);
  const alpha = new Float32Array(count);
  const sizes = new Float32Array(count);

  for (let i = 0; i < count; i += 1) {
    const base = i * strideBytes;
    if (base + strideBytes > dv.byteLength) break;
    const readF = (idx: number) =>
      idx >= 0 ? readers[idx].read(dv, base + offsets[idx]) : 0;

    pos[i * 3] = readF(ix);
    pos[i * 3 + 1] = readF(iy);
    pos[i * 3 + 2] = readF(iz);

    if (ir >= 0 && ig >= 0 && ib >= 0) {
      col[i * 3] = Math.max(0, Math.min(1, 0.5 + C0 * readF(ir)));
      col[i * 3 + 1] = Math.max(0, Math.min(1, 0.5 + C0 * readF(ig)));
      col[i * 3 + 2] = Math.max(0, Math.min(1, 0.5 + C0 * readF(ib)));
    } else if (icr >= 0) {
      col[i * 3] = Math.min(1, readF(icr) / 255);
      col[i * 3 + 1] = Math.min(1, readF(icg) / 255);
      col[i * 3 + 2] = Math.min(1, readF(icb) / 255);
    } else {
      col[i * 3] = 0.22;
      col[i * 3 + 1] = 0.74;
      col[i * 3 + 2] = 0.97;
    }

    alpha[i] = iop >= 0 ? sigmoid(readF(iop)) : 0.85;
    if (is0 >= 0 && is1 >= 0 && is2 >= 0) {
      const rAvg =
        (Math.exp(readF(is0)) + Math.exp(readF(is1)) + Math.exp(readF(is2))) / 3;
      sizes[i] = Math.max(0.08, Math.min(0.65, rAvg * 7.5));
    } else {
      sizes[i] = 0.14;
    }
  }

  const geo = new THREE.BufferGeometry();
  geo.setAttribute("position", new THREE.BufferAttribute(pos, 3));
  geo.setAttribute("color", new THREE.BufferAttribute(col, 3));
  geo.setAttribute("aAlpha", new THREE.BufferAttribute(alpha, 1));
  geo.setAttribute("aSize", new THREE.BufferAttribute(sizes, 1));
  geo.computeBoundingBox();
  return { geometry: geo, count };
}

export const GaussianSplatObject = memo(function GaussianSplatObject({
  projectId,
  representationId,
  format,
  nodeId,
  visible,
  isSelected,
  showBoundingBox,
  onSelect,
}: {
  projectId: string;
  representationId: string;
  format: string;
  nodeId: string;
  visible: boolean;
  isSelected: boolean;
  showBoundingBox: boolean;
  onSelect: (nodeId: string) => void;
}) {
  const [splat, setSplat] = useState<ParsedSplatGeometry | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    const url = getRepresentationContentUrl(projectId, representationId);
    let activeGeo: THREE.BufferGeometry | null = null;

    void loadGaussianSplatGeometry(url, format, controller.signal)
      .then((res) => {
        if (controller.signal.aborted) {
          res.geometry.dispose();
          return;
        }
        activeGeo = res.geometry;
        setSplat(res);
      })
      .catch((err) => {
        if (!controller.signal.aborted) console.error("GaussianSplatObject:", err);
      });

    return () => {
      controller.abort();
      activeGeo?.dispose();
    };
  }, [projectId, representationId, format]);

  const shaderMaterial = useMemo(() => {
    return new THREE.ShaderMaterial({
      transparent: true,
      depthWrite: false,
      vertexColors: true,
      uniforms: {
        uScale: { value: 680.0 },
      },
      vertexShader: `
        attribute float aAlpha;
        attribute float aSize;
        varying vec3 vColor;
        varying float vAlpha;
        uniform float uScale;
        void main() {
          vColor = color;
          vAlpha = aAlpha;
          vec4 mvPosition = modelViewMatrix * vec4(position, 1.0);
          gl_PointSize = clamp((aSize * uScale) / max(0.35, -mvPosition.z), 8.0, 56.0);
          gl_Position = projectionMatrix * mvPosition;
        }
      `,
      fragmentShader: `
        varying vec3 vColor;
        varying float vAlpha;
        void main() {
          vec2 cxy = 2.0 * gl_PointCoord - 1.0;
          float r2 = dot(cxy, cxy);
          if (r2 > 1.0) discard;
          float gauss = exp(-r2 * 2.6) * vAlpha;
          gl_FragColor = vec4(vColor, gauss);
        }
      `,
    });
  }, []);

  useEffect(() => {
    return () => {
      shaderMaterial.dispose();
    };
  }, [shaderMaterial]);

  const bboxHelper = useMemo(() => {
    if (!splat?.geometry.boundingBox) return null;
    return new THREE.Box3Helper(
      splat.geometry.boundingBox,
      new THREE.Color(isSelected ? "#38bdf8" : "#a855f7")
    );
  }, [splat, isSelected]);

  useEffect(() => {
    return () => {
      if (bboxHelper) {
        bboxHelper.geometry.dispose();
        (bboxHelper.material as THREE.Material).dispose();
      }
    };
  }, [bboxHelper]);

  if (!visible || !splat) return null;

  return (
    <group name={`gaussian_splat_${nodeId}`}>
      <points
        geometry={splat.geometry}
        material={shaderMaterial}
        onClick={(e) => {
          e.stopPropagation();
          onSelect(nodeId);
        }}
      />
      {showBoundingBox && bboxHelper && <primitive object={bboxHelper} />}
    </group>
  );
});
