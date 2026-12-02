"use client";

import { useRef, useState, type DragEvent } from "react";
import {
  AlertCircle,
  CheckCircle2,
  RotateCcw,
  Trash2,
  UploadCloud,
  X,
} from "lucide-react";

import { Badge, Button } from "@/components/ui";
import { useAssetFormatsQuery } from "@/lib/queries";
import { useAssetUploader } from "./useAssetUploader";

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function AssetUploadPanel({ projectId }: { projectId: string }) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [showFormats, setShowFormats] = useState(false);

  const formatsQuery = useAssetFormatsQuery(projectId);
  const {
    projectQueue,
    enqueueFiles,
    cancelUpload,
    retryUpload,
    removeUploadItem,
    clearCompletedUploads,
  } = useAssetUploader(projectId);

  const handleDrop = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setDragging(false);
    if (e.dataTransfer.files?.length) {
      enqueueFiles(e.dataTransfer.files);
    }
  };

  return (
    <div className="space-y-3">
      {/* Drag & Drop + File Browser Area */}
      <div
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={handleDrop}
        className={`border border-dashed p-3 text-center transition-colors ${
          dragging
            ? "border-stark-accent bg-stark-accentMuted/30"
            : "border-stark-borderStrong bg-stark-panel/70 hover:border-stark-accent/60"
        }`}
      >
        <input
          ref={inputRef}
          type="file"
          multiple
          accept=".jpg,.jpeg,.png,.webp,image/jpeg,image/png,image/webp"
          className="hidden"
          onChange={(e) => {
            if (e.target.files?.length) {
              enqueueFiles(e.target.files);
              e.target.value = "";
            }
          }}
        />
        <UploadCloud className="mx-auto h-5 w-5 text-stark-accent" />
        <div className="mt-1.5 font-mono text-[11px] font-medium text-stark-text">
          Drop source photographs here
        </div>
        <div className="mt-0.5 font-mono text-[10px] text-stark-dim">
          JPG, JPEG, PNG, WebP · Max 25 MB/file
        </div>
        <div className="mt-2.5 flex justify-center">
          <Button
            type="button"
            variant="primary"
            size="sm"
            onClick={() => inputRef.current?.click()}
          >
            Browse Files
          </Button>
        </div>
      </div>

      {/* Format Compatibility Disclosure */}
      <div className="border border-stark-border bg-stark-panel/60 px-2.5 py-1.5 font-mono text-[10px]">
        <button
          type="button"
          onClick={() => setShowFormats((v) => !v)}
          className="flex w-full items-center justify-between text-stark-muted hover:text-stark-text"
        >
          <span>FORMAT COMPATIBILITY</span>
          <span className="text-stark-accent">{showFormats ? "HIDE" : "VIEW"}</span>
        </button>

        {showFormats && (
          <div className="mt-2 space-y-1 border-t border-stark-border pt-2">
            {(formatsQuery.data ?? []).map((fmt) => (
              <div
                key={fmt.extension}
                className="flex items-center justify-between gap-2 text-[10px]"
              >
                <span className="text-stark-text">{fmt.extension}</span>
                <Badge tone={fmt.supportedForUpload ? "ok" : "neutral"}>
                  {fmt.supportedForUpload ? "ACTIVE" : "RESERVED"}
                </Badge>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Upload Queue */}
      {projectQueue.length > 0 && (
        <div className="space-y-2 border border-stark-border bg-stark-panel p-2.5">
          <div className="flex items-center justify-between font-mono text-[10px]">
            <span className="uppercase tracking-wider text-stark-muted">
              UPLOAD QUEUE ({projectQueue.length})
            </span>
            <button
              type="button"
              onClick={clearCompletedUploads}
              className="text-stark-dim hover:text-stark-text"
            >
              CLEAR DONE
            </button>
          </div>

          <div className="max-h-48 space-y-2 overflow-y-auto pr-0.5">
            {projectQueue.map((item) => (
              <div
                key={item.id}
                className="border border-stark-border bg-stark-surface p-2 font-mono text-[10px]"
              >
                <div className="flex items-center justify-between gap-1.5">
                  <span className="truncate font-medium text-stark-text" title={item.filename}>
                    {item.filename}
                  </span>
                  <div className="flex shrink-0 items-center gap-1">
                    {(item.status === "uploading" || item.status === "queued") && (
                      <button
                        type="button"
                        title="Cancel upload"
                        onClick={() => cancelUpload(item.id)}
                        className="p-0.5 text-stark-muted hover:text-stark-fault"
                      >
                        <X className="h-3.5 w-3.5" />
                      </button>
                    )}
                    {(item.status === "failed" || item.status === "cancelled") && (
                      <button
                        type="button"
                        title="Retry upload"
                        onClick={() => retryUpload(item.id)}
                        className="p-0.5 text-stark-accent hover:text-stark-text"
                      >
                        <RotateCcw className="h-3.5 w-3.5" />
                      </button>
                    )}
                    {item.status !== "uploading" && (
                      <button
                        type="button"
                        title="Dismiss"
                        onClick={() => removeUploadItem(item.id)}
                        className="p-0.5 text-stark-dim hover:text-stark-text"
                      >
                        <Trash2 className="h-3 w-3" />
                      </button>
                    )}
                  </div>
                </div>

                <div className="mt-1 flex items-center justify-between text-stark-dim">
                  <span>{formatBytes(item.size)}</span>
                  {item.status === "completed" ? (
                    <span className="flex items-center gap-1 text-stark-ok">
                      <CheckCircle2 className="h-3 w-3" />
                      <span>READY</span>
                    </span>
                  ) : item.status === "failed" || item.status === "cancelled" ? (
                    <span className="flex items-center gap-1 text-stark-fault">
                      <AlertCircle className="h-3 w-3" />
                      <span className="uppercase">{item.status}</span>
                    </span>
                  ) : (
                    <span className="text-stark-accent">{item.progress}%</span>
                  )}
                </div>

                {(item.status === "uploading" || item.status === "queued") && (
                  <div className="mt-1.5 h-1 w-full bg-stark-border">
                    <div
                      className="h-1 bg-stark-accent transition-all"
                      style={{ width: `${item.progress}%` }}
                    />
                  </div>
                )}

                {item.error && (
                  <p className="mt-1 text-[10px] leading-snug text-stark-fault">
                    {item.error}
                  </p>
                )}
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
