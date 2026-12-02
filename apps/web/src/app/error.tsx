"use client";

import { Button, Panel } from "@/components/ui";

export default function ErrorPage({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  return (
    <div className="flex h-full items-center justify-center p-6">
      <Panel title="ROUTE FAULT" subtitle="APPLICATION ERROR" className="w-full max-w-lg">
        <p className="font-mono text-xs text-stark-fault">
          {error.message || "An unexpected route error occurred."}
        </p>
        <div className="mt-4 flex justify-end">
          <Button variant="primary" size="sm" onClick={reset}>
            RETRY ROUTE
          </Button>
        </div>
      </Panel>
    </div>
  );
}
