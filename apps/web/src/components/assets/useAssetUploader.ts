"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useRef } from "react";

import { ApiClientError, uploadAssetWithProgress } from "@/lib/api";
import { queryKeys } from "@/lib/query-keys";
import { useWorkspaceStore, type UploadQueueItem } from "@/stores/workspace-store";

const ALLOWED_EXTS = new Set([".jpg", ".jpeg", ".png", ".webp"]);
const MAX_CLIENT_HINT_BYTES = 25 * 1024 * 1024;

export function useAssetUploader(projectId: string) {
  const queryClient = useQueryClient();
  const abortHandles = useRef<Map<string, () => void>>(new Map());

  const {
    uploadQueue,
    activeCaptureSetId,
    addUploadItems,
    updateUploadItem,
    removeUploadItem,
    clearCompletedUploads,
    setSelectedAssetId,
  } = useWorkspaceStore();

  const startSingleUpload = useCallback(
    async (item: UploadQueueItem) => {
      updateUploadItem(item.id, {
        status: "uploading",
        progress: 0,
        error: null,
      });

      const ext = item.filename.includes(".")
        ? `.${item.filename.split(".").pop()?.toLowerCase() ?? ""}`
        : "";

      if (!ALLOWED_EXTS.has(ext)) {
        updateUploadItem(item.id, {
          status: "failed",
          progress: 0,
          error: `Unsupported extension '${ext || "none"}'. Allowed: JPG, JPEG, PNG, WebP.`,
        });
        return;
      }

      if (item.size > MAX_CLIENT_HINT_BYTES) {
        updateUploadItem(item.id, {
          status: "failed",
          progress: 0,
          error: "File exceeds 25 MB maximum upload limit.",
        });
        return;
      }

      const { promise, abort } = uploadAssetWithProgress({
        projectId: item.projectId,
        file: item.file,
        captureSetId: item.captureSetId,
        onProgress: (percent) => {
          updateUploadItem(item.id, { progress: percent });
        },
      });

      abortHandles.current.set(item.id, abort);

      try {
        const asset = await promise;
        abortHandles.current.delete(item.id);
        updateUploadItem(item.id, {
          status: "completed",
          progress: 100,
          error: null,
        });
        setSelectedAssetId(asset.id);
        void queryClient.invalidateQueries({
          queryKey: queryKeys.assetsRoot(item.projectId),
        });
        void queryClient.invalidateQueries({
          queryKey: queryKeys.captureSets(item.projectId),
        });
        void queryClient.invalidateQueries({
          queryKey: queryKeys.projectsRoot,
        });
      } catch (err) {
        abortHandles.current.delete(item.id);
        if (err instanceof ApiClientError && err.code === "UPLOAD_CANCELLED") {
          updateUploadItem(item.id, {
            status: "cancelled",
            error: "Cancelled by user.",
          });
          return;
        }
        updateUploadItem(item.id, {
          status: "failed",
          error:
            err instanceof Error ? err.message : "Upload failed unexpectedly.",
        });
      }
    },
    [queryClient, setSelectedAssetId, updateUploadItem]
  );

  const enqueueFiles = useCallback(
    (files: FileList | File[]) => {
      const list = Array.from(files);
      if (list.length === 0) return;

      const items: UploadQueueItem[] = list.map((file) => ({
        id:
          typeof crypto !== "undefined" && "randomUUID" in crypto
            ? crypto.randomUUID()
            : `${Date.now()}-${Math.random().toString(16).slice(2)}`,
        projectId,
        file,
        filename: file.name,
        size: file.size,
        progress: 0,
        status: "queued",
        error: null,
        captureSetId: activeCaptureSetId,
      }));

      addUploadItems(items);
      for (const item of items) {
        void startSingleUpload(item);
      }
    },
    [activeCaptureSetId, addUploadItems, projectId, startSingleUpload]
  );

  const cancelUpload = useCallback(
    (id: string) => {
      const abort = abortHandles.current.get(id);
      if (abort) {
        abort();
      } else {
        updateUploadItem(id, {
          status: "cancelled",
          error: "Cancelled by user.",
        });
      }
    },
    [updateUploadItem]
  );

  const retryUpload = useCallback(
    (id: string) => {
      const target = useWorkspaceStore
        .getState()
        .uploadQueue.find((u) => u.id === id);
      if (!target) return;
      void startSingleUpload(target);
    },
    [startSingleUpload]
  );

  const projectQueue = uploadQueue.filter((item) => item.projectId === projectId);

  return {
    projectQueue,
    enqueueFiles,
    cancelUpload,
    retryUpload,
    removeUploadItem,
    clearCompletedUploads: () => clearCompletedUploads(projectId),
  };
}
