"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { ArrowRight, Layers, Lock } from "lucide-react";

import { Badge, Button, Field, Input, Panel, Spinner, ThemeToggleButton } from "@/components/ui";
import { ApiClientError } from "@/lib/api";
import { useLoginMutation } from "@/lib/queries";

export default function LoginPage() {
  const router = useRouter();
  const loginMutation = useLoginMutation();

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [formError, setFormError] = useState<string | null>(null);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setFormError(null);

    if (!email.trim() || !password) {
      setFormError("Email and password are required.");
      return;
    }

    try {
      await loginMutation.mutateAsync({
        email: email.trim(),
        password,
      });
      router.replace("/projects");
      router.refresh();
    } catch (err) {
      if (err instanceof ApiClientError) {
        setFormError(err.message);
      } else {
        setFormError("Unable to sign in. Please verify API connectivity.");
      }
    }
  };

  return (
    <div className="stark-grid-bg relative flex min-h-screen w-screen flex-col items-center justify-center bg-stark-canvas p-4">
      <div className="absolute right-4 top-4">
        <ThemeToggleButton showLabel />
      </div>
      <div className="mb-6 flex items-center gap-3">
        <span className="flex h-10 w-10 items-center justify-center rounded-starkMd border border-stark-accent/60 bg-stark-accentMuted/40 text-stark-accent shadow-sm">
          <Layers className="h-5 w-5" />
        </span>
        <div>
          <div className="font-sans text-base font-bold tracking-tight text-stark-text">
            STARK INTERFACE
          </div>
          <div className="font-sans text-xs text-stark-dim">
            Visual 3D Design, Spatial Reconstruction &amp; AI Studio
          </div>
        </div>
      </div>

      <Panel
        title="Sign In"
        subtitle="Workspace Session"
        headerAction={<Badge tone="accent">Secure Session</Badge>}
        className="w-full max-w-md"
      >
        <form onSubmit={(e) => void handleSubmit(e)} className="space-y-4">
          {formError && (
            <div
              role="alert"
              className="rounded-starkSm border border-stark-fault/50 bg-stark-fault/10 px-3 py-2 font-sans text-xs text-stark-fault"
            >
              {formError}
            </div>
          )}

          <Field label="Email Address" htmlFor="login-email">
            <Input
              id="login-email"
              type="email"
              autoComplete="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="operator@stark.engineering"
            />
          </Field>

          <Field label="Password" htmlFor="login-password">
            <Input
              id="login-password"
              type="password"
              autoComplete="current-password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="••••••••••••"
            />
          </Field>

          <Button
            type="submit"
            variant="primary"
            disabled={loginMutation.isPending}
            className="w-full py-2.5"
          >
            {loginMutation.isPending ? (
              <>
                <Spinner size="sm" />
                <span>Signing in...</span>
              </>
            ) : (
              <>
                <Lock className="h-3.5 w-3.5" />
                <span>Sign In to Workspace</span>
                <ArrowRight className="h-3.5 w-3.5" />
              </>
            )}
          </Button>
        </form>

        <div className="mt-4 flex items-center justify-between border-t border-stark-border pt-3 font-sans text-xs text-stark-muted">
          <span>New to STARK Interface?</span>
          <Link
            href="/register"
            className="font-medium text-stark-accent hover:underline"
          >
            Create Account →
          </Link>
        </div>
      </Panel>
    </div>
  );
}
