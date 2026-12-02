"use client";

export default function GlobalError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  return (
    <html lang="en" className="dark">
      <body className="flex min-h-screen items-center justify-center bg-[#090b0f] p-6 font-mono text-[#e2e8f0]">
        <div className="w-full max-w-lg border border-[#242c3d] bg-[#141923] p-5">
          <h1 className="text-xs font-semibold uppercase tracking-widest text-[#ef4444]">
            CRITICAL SHELL FAULT
          </h1>
          <p className="mt-2 text-xs text-[#8b98ae]">
            {error.message || "Fatal application boundary fault."}
          </p>
          <button
            type="button"
            onClick={reset}
            className="mt-4 border border-[#38bdf8]/60 bg-[#0c4a6e]/60 px-3 py-1.5 text-xs text-[#38bdf8]"
          >
            RELOAD SHELL
          </button>
        </div>
      </body>
    </html>
  );
}
