"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { ErrorBanner } from "../../components/ui/Empty";
import { Input } from "../../components/ui/Input";
import { LogoMark } from "../../components/ui/Logo";
import { AroApiError, setSession } from "../../lib/api";
import { login } from "../../lib/endpoints";

export default function LoginPage() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const res = await login({ email: email.trim(), password });
      setSession(res.token, res.user_id);
      router.replace(res.onboarding_done ? "/today" : "/onboarding");
    } catch (err) {
      const msg = err instanceof AroApiError
        ? err.detail || err.message
        : err instanceof Error ? err.message : "Login failed.";
      setError(msg);
      setSubmitting(false);
    }
  }

  return (
    <div className="space-y-6 pt-6">
      <header className="flex flex-col items-center space-y-3 text-center">
        <span className="flex h-14 w-14 items-center justify-center rounded-2xl bg-brand-100 text-brand-700 shadow-sm">
          <LogoMark size={28} />
        </span>
        <div className="space-y-1">
          <h1 className="text-2xl font-semibold tracking-tight text-cocoa-900">
            Welcome back
          </h1>
          <p className="text-sm text-cocoa-500">
            Sign in to pick up where you left off.
          </p>
        </div>
      </header>

      <Card>
        <form onSubmit={onSubmit} className="space-y-4" noValidate>
          {error && <ErrorBanner title="Couldn't sign in" detail={error} />}
          <Input
            label="Email"
            type="email"
            autoComplete="email"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
          />
          <Input
            label="Password"
            type="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
          <Button type="submit" disabled={submitting} className="w-full">
            {submitting ? "Signing in…" : "Sign in"}
          </Button>
        </form>
      </Card>

      <p className="text-center text-sm text-cocoa-700">
        Don&apos;t have an account?{" "}
        <Link
          href="/signup"
          className="font-medium text-brand-700 underline-offset-4 hover:underline"
        >
          Create one
        </Link>
      </p>
    </div>
  );
}
