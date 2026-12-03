"use client";

import { Keyboard } from "lucide-react";

import { Button, Modal } from "@/components/ui";
import { useWorkspaceStore } from "@/stores/workspace-store";

const SHORTCUT_GROUPS: ReadonlyArray<{
  title: string;
  items: ReadonlyArray<{ keys: string; desc: string }>;
}> = [
  {
    title: "3D Tools & Manipulation",
    items: [
      { keys: "V or Q", desc: "Select & directly drag objects on floor" },
      { keys: "W", desc: "Move handle (X / Y / Z axes)" },
      { keys: "E", desc: "Rotate ring & angle snap" },
      { keys: "R", desc: "Resize corner & edge handles" },
      { keys: "G", desc: "Toggle grid & angle snap" },
      { keys: "Alt (Drag)", desc: "Temporarily suspend snapping while dragging" },
      { keys: "Esc", desc: "Cancel active drag, placement, or clear selection" },
    ],
  },
  {
    title: "Editing Actions",
    items: [
      { keys: "Ctrl / Cmd + Z", desc: "Undo last change" },
      { keys: "Ctrl / Cmd + Shift + Z", desc: "Redo change" },
      { keys: "Ctrl / Cmd + D", desc: "Duplicate selected object or group" },
      { keys: "Ctrl / Cmd + C / X / V", desc: "Copy, cut & paste selected objects" },
      { keys: "Ctrl / Cmd + G", desc: "Group selected objects" },
      { keys: "Ctrl / Cmd + Shift + G", desc: "Ungroup selected group" },
      { keys: "Ctrl / Cmd + A", desc: "Select all objects in active scene" },
      { keys: "Alt + R", desc: "Reset transform of selected object(s)" },
      { keys: "Delete / Backspace", desc: "Delete unlocked selected object" },
    ],
  },
  {
    title: "Camera & Workspace",
    items: [
      { keys: "Left Drag (empty space)", desc: "Rotate camera around scene" },
      { keys: "Right / Shift+Mid Drag", desc: "Pan camera smoothly" },
      { keys: "Mouse Wheel", desc: "Zoom in and out" },
      { keys: "F", desc: "Focus camera smoothly on selected object" },
      { keys: "Double-Click Object", desc: "Optional focus (off by default, View menu)" },
      { keys: "Shift + F", desc: "Toggle fullscreen canvas" },
      { keys: "Ctrl / Cmd + K", desc: "Open quick Command Palette" },
    ],
  },
];

export function KeyboardShortcutsModal() {
  const open = useWorkspaceStore((s) => s.shortcutsHelpOpen);
  const setOpen = useWorkspaceStore((s) => s.setShortcutsHelpOpen);

  return (
    <Modal
      open={open}
      onClose={() => setOpen(false)}
      title="Controls & Keyboard Shortcuts"
      subtitle="Navigate and edit 3D designs quickly"
      icon={<Keyboard className="h-4 w-4" />}
      maxWidthClass="max-w-xl"
      footer={
        <Button variant="primary" size="sm" onClick={() => setOpen(false)}>
          Done
        </Button>
      }
    >
      <div className="space-y-4 font-sans text-xs">
        {SHORTCUT_GROUPS.map((grp) => (
          <div key={grp.title} className="space-y-1.5">
            <h3 className="text-[11px] font-semibold uppercase tracking-wider text-stark-accent">
              {grp.title}
            </h3>
            <div className="divide-y divide-stark-border rounded-starkMd border border-stark-border bg-stark-surface">
              {grp.items.map((item) => (
                <div
                  key={item.keys}
                  className="flex items-center justify-between gap-3 px-3 py-2"
                >
                  <span className="text-stark-muted">{item.desc}</span>
                  <kbd className="shrink-0 rounded border border-stark-borderStrong bg-stark-panel px-2 py-0.5 font-mono text-[10px] text-stark-text">
                    {item.keys}
                  </kbd>
                </div>
              ))}
            </div>
          </div>
        ))}
      </div>
    </Modal>
  );
}
