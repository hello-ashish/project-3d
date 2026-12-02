import Link from "next/link";

import { Button, Panel } from "@/components/ui";

export default function NotFound() {
  return (
    <div className="flex min-h-screen items-center justify-center bg-stark-canvas p-6">
      <Panel title="404 // ROUTE UNDEFINED" className="w-full max-w-md">
        <p className="font-mono text-xs text-stark-muted">
          The requested workstation route does not exist.
        </p>
        <div className="mt-4 flex justify-end">
          <Link href="/projects">
            <Button variant="primary" size="sm">
              RETURN TO DASHBOARD
            </Button>
          </Link>
        </div>
      </Panel>
    </div>
  );
}
