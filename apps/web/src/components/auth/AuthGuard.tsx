"use client";

import { useRouter } from "next/navigation";
import { useEffect, type ReactNode } from "react";

import { LoadingFrame } from "@/components/feedback/LoadingFrame";
import { useSessionQuery } from "@/lib/queries";

export function AuthGuard({ children }: { children: ReactNode }) {
  const router = useRouter();
  const { data, isLoading, isError } = useSessionQuery();

  useEffect(() => {
    if (!isLoading && (isError || !data)) {
      router.replace("/login");
    }
  }, [isLoading, isError, data, router]);

  if (isLoading) {
    return (
      <div className="flex h-screen w-screen items-center justify-center bg-stark-canvas p-6">
        <div className="w-full max-w-md">
          <LoadingFrame label="VERIFYING SESSION CREDENTIALS..." />
        </div>
      </div>
    );
  }

  if (isError || !data) {
    return null;
  }

  return <>{children}</>;
}
