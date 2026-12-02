import type { LengthUnit, ProjectCategory } from "@stark/shared-types";

export const PROJECT_CATEGORIES: ReadonlyArray<{
  value: ProjectCategory;
  label: string;
}> = [
  { value: "building", label: "Building" },
  { value: "interior", label: "Interior" },
  { value: "furniture", label: "Furniture" },
  { value: "machine", label: "Machine" },
  { value: "vehicle", label: "Vehicle" },
  { value: "natural_environment", label: "Natural environment" },
  { value: "general", label: "General / Unknown" },
];

export const UNIT_SYSTEMS: ReadonlyArray<{
  value: LengthUnit;
  label: string;
  shortLabel: string;
}> = [
  { value: "meter", label: "Meters (1 unit = 1 m)", shortLabel: "m" },
  { value: "centimeter", label: "Centimeters (1 unit = 1 cm)", shortLabel: "cm" },
  { value: "millimeter", label: "Millimeters (1 unit = 1 mm)", shortLabel: "mm" },
];

export function formatCategoryLabel(category: ProjectCategory): string {
  return (
    PROJECT_CATEGORIES.find((c) => c.value === category)?.label ??
    "General / Unknown"
  );
}

export function formatUnitShort(unit: LengthUnit): string {
  return UNIT_SYSTEMS.find((u) => u.value === unit)?.shortLabel ?? "m";
}

export function formatTimestamp(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}
