"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { ArrowRight, Layers, UserPlus } from "lucide-react";

import { Badge, Button, Field, Input, Panel, Spinner, ThemeToggleButton } from "@/components/ui";
import { ApiClientError } from "@/lib/api";
import { useRegisterMutation } from "@/lib/queries";

export default function RegisterPage() {
  const router = useRouter();
  const registerMutation = useRegisterMutation();

  const [displayName, setDisplayName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [formError, setFormError] = useState<string | null>(null);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setFormError(null);

    if (displayName.trim().length < 2) {
      setFormError("Display name must be at least 2 characters.");
      return;
    }
    if (password.length < 8) {
      setFormError("Password must be at least 8 characters.");
      return;
    }
    if (password !== confirmPassword) {
      setFormError("Passwords do not match.");
      return;
    }

    try {
      await registerMutation.mutateAsync({
        displayName: displayName.trim(),
        email: email.trim(),
        password,
      });
      router.replace("/projects");
      router.refresh();
    } catch (err) {
      if (err instanceof ApiClientError) {
        setFormError(err.message);
      } else {
        setFormError("Unable to register account. Please verify API connectivity.");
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
            Create Your 3D Design Studio Account
          </div>
        </div>
      </div>

      <Panel
        title="Create Account"
        subtitle="New Studio Member"
        headerAction={<Badge tone="accent">Argon2id</Badge>}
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

          <Field label="Display Name" htmlFor="reg-name">
            <Input
              id="reg-name"
              type="text"
              required
              minLength={2}
              maxLength={120}
              value={displayName}
              onChange={(e) => setDisplayName(e.target.value)}
              placeholder="A. Vance"
            />
          </Field>

          <Field label="Email Address" htmlFor="reg-email">
            <Input
              id="reg-email"
              type="email"
              autoComplete="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="operator@stark.engineering"
            />
          </Field>

          <Field label="Password" hint="Minimum 8 characters" htmlFor="reg-password">
            <Input
              id="reg-password"
              type="password"
              autoComplete="new-password"
              required
              minLength={8}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="••••••••••••"
            />
          </Field>

          <Field label="Confirm Password" htmlFor="reg-confirm">
            <Input
              id="reg-confirm"
              type="password"
              autoComplete="new-password"
              required
              minLength={8}
              value={confirmPassword}
              onChange={(e) => setConfirmPassword(e.target.value)}
              placeholder="••••••••••••"
            />
          </Field>

          <Button
            type="submit"
            variant="primary"
            disabled={registerMutation.isPending}
            className="w-full py-2.5"
          >
            {registerMutation.isPending ? (
              <>
                <Spinner size="sm" />
                <span>Creating account...</span>
              </>
            ) : (
              <>
                <UserPlus className="h-3.5 w-3.5" />
                <span>Create Account</span>
                <ArrowRight className="h-3.5 w-3.5" />
              </>
            )}
          </Button>
        </form>

        <div className="mt-4 flex items-center justify-between border-t border-stark-border pt-3 font-sans text-xs text-stark-muted">
          <span>Already have an account?</span>
          <Link href="/login" className="font-medium text-stark-accent hover:underline">
            Sign In →
          </Link>
        </div>
      </Panel>
    </div>
  );
}
