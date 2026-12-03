export interface ShortcutTargetLike {
  tagName?: string;
  isContentEditable?: boolean;
  getAttribute?: (name: string) => string | null;
  closest?: (selector: string) => unknown;
}

export interface ShortcutEventLike {
  key: string;
  code?: string;
  ctrlKey?: boolean;
  metaKey?: boolean;
  shiftKey?: boolean;
  altKey?: boolean;
  defaultPrevented?: boolean;
  repeat?: boolean;
  target: EventTarget | ShortcutTargetLike | null;
}

export interface WorkspaceRootLike {
  contains: (node: Node | null) => boolean;
}

const EDITABLE_TAGS = new Set(["INPUT", "TEXTAREA", "SELECT", "OPTION"]);
const EDITABLE_ROLES = new Set([
  "textbox",
  "searchbox",
  "combobox",
  "spinbutton",
  "slider",
]);

/** Returns true when keyboard input originates inside an editable field or input control. */
export function isEditableTarget(target: unknown): boolean {
  if (!target || typeof target !== "object") return false;
  const el = target as ShortcutTargetLike;
  const tag = (el.tagName ?? "").toUpperCase();
  if (EDITABLE_TAGS.has(tag)) return true;
  if (el.isContentEditable) return true;
  const ceAttr = el.getAttribute?.("contenteditable");
  if (ceAttr === "" || ceAttr === "true" || ceAttr === "plaintext-only") {
    return true;
  }
  const role = (el.getAttribute?.("role") ?? "").toLowerCase();
  if (EDITABLE_ROLES.has(role)) return true;
  if (
    typeof el.closest === "function" &&
    (el.closest("input, textarea, select, [contenteditable='true'], [contenteditable='']") ||
      el.closest("[role='textbox'], [role='searchbox'], [role='combobox']"))
  ) {
    return true;
  }
  return false;
}

/**
 * Determines whether a keyboard event belongs to the active 3D workspace
 * rather than typing in an input, modal dialog, or outside route.
 */
export function shouldHandleWorkspaceShortcut(
  event: ShortcutEventLike,
  workspaceRoot: WorkspaceRootLike | null,
  activeElement?: unknown,
  hasOpenDialog: boolean = false
): boolean {
  if (event.defaultPrevented) return false;
  if (event.repeat) return false;
  if (isEditableTarget(event.target)) return false;
  if (activeElement && isEditableTarget(activeElement)) return false;
  if (hasOpenDialog) return false;

  const targetObj = event.target as ShortcutTargetLike | null;
  if (
    targetObj &&
    typeof targetObj.closest === "function" &&
    targetObj.closest("[role='dialog'], [aria-modal='true'], [role='menu']")
  ) {
    return false;
  }

  if (!workspaceRoot) return false;

  const targetInside = event.target
    ? workspaceRoot.contains(event.target as Node)
    : false;
  const activeInside = activeElement
    ? workspaceRoot.contains(activeElement as Node)
    : false;

  return targetInside || activeInside;
}

export type ResolvedWorkspaceShortcutAction =
  | { type: "set_tool"; tool: "select" | "move" | "rotate" | "scale" | "push_pull" }
  | { type: "toggle_snap" }
  | { type: "focus_selected" }
  | { type: "delete_selected" }
  | { type: "duplicate_selected" }
  | { type: "copy_selected" }
  | { type: "cut_selected" }
  | { type: "paste_clipboard" }
  | { type: "group_selected" }
  | { type: "ungroup_selected" }
  | { type: "select_all" }
  | { type: "reset_transform" }
  | { type: "undo" }
  | { type: "redo" }
  | { type: "escape" }
  | { type: "toggle_command_palette" }
  | { type: "toggle_help" }
  | null;

/** Pure mapper translating a validated workspace key event into a discrete workspace command. */
export function resolveWorkspaceShortcutAction(
  event: ShortcutEventLike
): ResolvedWorkspaceShortcutAction {
  const key = event.key;
  const lower = key.toLowerCase();
  const mod = Boolean(event.metaKey || event.ctrlKey);

  if (key === "Escape") {
    return { type: "escape" };
  }

  if (mod && lower === "k") {
    return { type: "toggle_command_palette" };
  }
  if (mod && lower === "z" && event.shiftKey) {
    return { type: "redo" };
  }
  if (mod && lower === "z" && !event.shiftKey) {
    return { type: "undo" };
  }
  if (mod && lower === "y") {
    return { type: "redo" };
  }
  if (mod && lower === "d") {
    return { type: "duplicate_selected" };
  }
  if (mod && lower === "c") {
    return { type: "copy_selected" };
  }
  if (mod && lower === "x") {
    return { type: "cut_selected" };
  }
  if (mod && lower === "v") {
    return { type: "paste_clipboard" };
  }
  if (mod && lower === "g" && event.shiftKey) {
    return { type: "ungroup_selected" };
  }
  if (mod && lower === "g" && !event.shiftKey) {
    return { type: "group_selected" };
  }
  if (mod && lower === "a") {
    return { type: "select_all" };
  }
  if (!mod && event.altKey && lower === "r") {
    return { type: "reset_transform" };
  }

  if (mod || event.altKey) {
    return null;
  }

  if (lower === "v" || lower === "q") {
    return { type: "set_tool", tool: "select" };
  }
  if (lower === "w") {
    return { type: "set_tool", tool: "move" };
  }
  if (lower === "e") {
    return { type: "set_tool", tool: "rotate" };
  }
  if (lower === "r") {
    return { type: "set_tool", tool: "scale" };
  }
  if (lower === "p") {
    return { type: "set_tool", tool: "push_pull" };
  }
  if (lower === "g") {
    return { type: "toggle_snap" };
  }
  if (lower === "f") {
    return { type: "focus_selected" };
  }
  if (key === "Delete" || key === "Backspace") {
    return { type: "delete_selected" };
  }
  if (key === "?" || (lower === "/" && event.shiftKey)) {
    return { type: "toggle_help" };
  }

  return null;
}
