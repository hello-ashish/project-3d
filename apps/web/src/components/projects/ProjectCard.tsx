"use client";

import Link from "next/link";
import type { Project } from "@stark/shared-types";
import {
  Copy,
  ExternalLink,
  MoreVertical,
  Pencil,
  Star,
  Tag,
  Trash2,
} from "lucide-react";

import { Badge, Popover } from "@/components/ui";
import { resolveApiUrl } from "@/lib/api";
import {
  formatCategoryLabel,
  formatTimestamp,
  formatUnitShort,
} from "./project-meta";

interface ProjectItemProps {
  project: Project;
  isFavorite: boolean;
  onToggleFavorite: (projectId: string) => void;
  onRename: (project: Project) => void;
  onDuplicate: (project: Project) => void;
  onChangeCategory: (project: Project) => void;
  onDelete: (project: Project) => void;
}

function EmptySceneGridPreview({ name }: { name: string }) {
  return (
    <svg
      viewBox="0 0 320 180"
      aria-hidden="true"
      className="h-full w-full bg-stark-surface text-stark-borderStrong"
    >
      <defs>
        <pattern id="starkCardGrid" width="24" height="24" patternUnits="userSpaceOnUse">
          <path
            d="M 24 0 L 0 0 0 24"
            fill="none"
            stroke="currentColor"
            strokeOpacity="0.35"
            strokeWidth="0.75"
          />
        </pattern>
      </defs>
      <rect width="320" height="180" fill="url(#starkCardGrid)" />
      {/* Subtle 3D perspective floor plane + axes */}
      <g transform="translate(160,96)">
        <polygon
          points="-72,22 0,-12 72,22 0,56"
          fill="rgba(56, 189, 248, 0.06)"
          stroke="rgba(56, 189, 248, 0.32)"
          strokeWidth="1"
        />
        <line x1="0" y1="22" x2="0" y2="-28" stroke="#10b981" strokeOpacity="0.65" strokeWidth="1.2" />
        <line x1="0" y1="22" x2="54" y2="22" stroke="#ef4444" strokeOpacity="0.65" strokeWidth="1.2" />
        <line x1="0" y1="22" x2="-36" y2="40" stroke="#38bdf8" strokeOpacity="0.75" strokeWidth="1.2" />
        <circle cx="0" cy="22" r="2.5" fill="#38bdf8" />
      </g>
      <text
        x="16"
        y="162"
        fill="currentColor"
        opacity="0.75"
        fontSize="10"
        fontFamily="sans-serif"
      >
        {name.slice(0, 28)} · Ready for 3D scene
      </text>
    </svg>
  );
}

function ProjectContextMenu({
  project,
  onRename,
  onDuplicate,
  onChangeCategory,
  onDelete,
}: Omit<ProjectItemProps, "isFavorite" | "onToggleFavorite">) {
  return (
    <Popover
      align="right"
      trigger={({ toggle }) => (
        <button
          type="button"
          aria-label={`Project options for ${project.name}`}
          onClick={(e) => {
            e.preventDefault();
            e.stopPropagation();
            toggle();
          }}
          className="flex h-7 w-7 items-center justify-center rounded-starkSm text-stark-muted transition-colors hover:bg-stark-elevated hover:text-stark-text"
        >
          <MoreVertical className="h-4 w-4" />
        </button>
      )}
    >
      {(close) => (
        <div role="menu" className="w-44 space-y-0.5">
          <Link
            href={`/projects/${project.id}`}
            onClick={close}
            className="flex items-center gap-2 rounded-starkSm px-2.5 py-1.5 font-sans text-xs text-stark-text hover:bg-stark-elevated"
          >
            <ExternalLink className="h-3.5 w-3.5 text-stark-accent" />
            <span>Open Workspace</span>
          </Link>
          <button
            type="button"
            onClick={() => {
              close();
              onDuplicate(project);
            }}
            className="flex w-full items-center gap-2 rounded-starkSm px-2.5 py-1.5 text-left font-sans text-xs text-stark-text hover:bg-stark-elevated"
          >
            <Copy className="h-3.5 w-3.5 text-stark-muted" />
            <span>Duplicate</span>
          </button>
          <button
            type="button"
            onClick={() => {
              close();
              onRename(project);
            }}
            className="flex w-full items-center gap-2 rounded-starkSm px-2.5 py-1.5 text-left font-sans text-xs text-stark-text hover:bg-stark-elevated"
          >
            <Pencil className="h-3.5 w-3.5 text-stark-muted" />
            <span>Rename</span>
          </button>
          <button
            type="button"
            onClick={() => {
              close();
              onChangeCategory(project);
            }}
            className="flex w-full items-center gap-2 rounded-starkSm px-2.5 py-1.5 text-left font-sans text-xs text-stark-text hover:bg-stark-elevated"
          >
            <Tag className="h-3.5 w-3.5 text-stark-muted" />
            <span>Change Category</span>
          </button>
          <button
            type="button"
            onClick={() => {
              close();
              onDelete(project);
            }}
            className="flex w-full items-center gap-2 rounded-starkSm px-2.5 py-1.5 text-left font-sans text-xs text-stark-fault hover:bg-stark-fault/10"
          >
            <Trash2 className="h-3.5 w-3.5" />
            <span>Delete</span>
          </button>
        </div>
      )}
    </Popover>
  );
}

export function ProjectCard({
  project,
  isFavorite,
  onToggleFavorite,
  onRename,
  onDuplicate,
  onChangeCategory,
  onDelete,
}: ProjectItemProps) {
  return (
    <article className="group flex flex-col overflow-hidden rounded-starkMd border border-stark-border bg-stark-panel transition-all hover:border-stark-borderStrong hover:bg-stark-elevated/40">
      <div className="relative h-36 w-full overflow-hidden border-b border-stark-border bg-stark-surface">
        <Link href={`/projects/${project.id}`} className="block h-full w-full">
          {project.thumbnailUrl ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img
              src={resolveApiUrl(project.thumbnailUrl) ?? undefined}
              alt={project.name}
              loading="lazy"
              className="h-full w-full object-cover"
            />
          ) : (
            <EmptySceneGridPreview name={project.name} />
          )}
        </Link>

        <button
          type="button"
          aria-label={isFavorite ? `Unfavorite ${project.name}` : `Favorite ${project.name}`}
          onClick={(e) => {
            e.preventDefault();
            e.stopPropagation();
            onToggleFavorite(project.id);
          }}
          className="absolute right-2 top-2 flex h-7 w-7 items-center justify-center rounded-starkSm border border-stark-border/80 bg-stark-canvas/80 text-stark-muted backdrop-blur-sm transition-colors hover:text-amber-300"
        >
          <Star className={`h-3.5 w-3.5 ${isFavorite ? "fill-amber-400 text-amber-400" : ""}`} />
        </button>
      </div>

      <div className="flex flex-1 flex-col gap-2.5 p-3.5">
        <div className="flex items-start justify-between gap-2">
          <div className="min-w-0 flex-1">
            <Link
              href={`/projects/${project.id}`}
              className="block truncate font-sans text-sm font-semibold text-stark-text transition-colors hover:text-stark-accent"
            >
              {project.name}
            </Link>
            <p className="mt-1 line-clamp-2 min-h-[2rem] font-sans text-xs text-stark-muted">
              {project.description || "3D design and spatial engineering workspace."}
            </p>
          </div>
          <ProjectContextMenu
            project={project}
            onRename={onRename}
            onDuplicate={onDuplicate}
            onChangeCategory={onChangeCategory}
            onDelete={onDelete}
          />
        </div>

        <div className="mt-auto flex items-center justify-between gap-2 border-t border-stark-border/70 pt-2.5">
          <div className="flex items-center gap-1.5">
            <Badge tone="neutral">{formatCategoryLabel(project.category)}</Badge>
            <Badge tone="accent">{formatUnitShort(project.unitSystem)}</Badge>
          </div>
          <span className="font-sans text-[11px] text-stark-dim">
            {formatTimestamp(project.updatedAt)}
          </span>
        </div>
      </div>
    </article>
  );
}

export function ProjectListRow({
  project,
  isFavorite,
  onToggleFavorite,
  onRename,
  onDuplicate,
  onChangeCategory,
  onDelete,
}: ProjectItemProps) {
  return (
    <div className="flex items-center justify-between gap-4 rounded-starkMd border border-stark-border bg-stark-panel px-4 py-3 transition-colors hover:border-stark-borderStrong hover:bg-stark-elevated/45">
      <div className="flex min-w-0 flex-1 items-center gap-3">
        <button
          type="button"
          aria-label={isFavorite ? `Unfavorite ${project.name}` : `Favorite ${project.name}`}
          onClick={() => onToggleFavorite(project.id)}
          className="text-stark-dim hover:text-amber-300"
        >
          <Star className={`h-4 w-4 ${isFavorite ? "fill-amber-400 text-amber-400" : ""}`} />
        </button>

        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <Link
              href={`/projects/${project.id}`}
              className="truncate font-sans text-sm font-semibold text-stark-text hover:text-stark-accent"
            >
              {project.name}
            </Link>
            <Badge tone="neutral">{formatCategoryLabel(project.category)}</Badge>
            <Badge tone="accent">{formatUnitShort(project.unitSystem)}</Badge>
          </div>
          <p className="mt-0.5 truncate font-sans text-xs text-stark-muted">
            {project.description || "No description"}
          </p>
        </div>
      </div>

      <div className="flex shrink-0 items-center gap-4">
        <span className="hidden font-sans text-xs text-stark-dim sm:inline">
          Updated {formatTimestamp(project.updatedAt)}
        </span>
        <Link
          href={`/projects/${project.id}`}
          className="rounded-starkSm border border-stark-borderStrong bg-stark-elevated px-3 py-1 font-sans text-xs font-medium text-stark-text transition-colors hover:border-stark-accent hover:text-stark-accent"
        >
          Open
        </Link>
        <ProjectContextMenu
          project={project}
          onRename={onRename}
          onDuplicate={onDuplicate}
          onChangeCategory={onChangeCategory}
          onDelete={onDelete}
        />
      </div>
    </div>
  );
}
