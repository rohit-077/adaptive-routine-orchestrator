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
import { signup } from "../../lib/endpoints";

export default function SignupPage() {
  const router = useRouter();
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    if (password.length < 8) {
      setError("Password must be at least 8 characters.");
      return;
    }
    if (password !== confirm) {
      setError("Passwords do not match.");
      return;
    }
    setSubmitting(true);
    try {
      const res = await signup({
        email: email.trim(),
        password,
        name: name.trim() || undefined,
      });
      setSession(res.token, res.user_id);
      router.replace("/onboarding");
    } catch (err) {
      const msg = err instanceof AroApiError
        ? err.detail || err.message
        : err instanceof Error ? err.message : "Sign up failed.";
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
            Create your account
          </h1>
          <p className="text-sm text-cocoa-500">
            A minute now — then we&apos;ll build your first plan together.
          </p>
        </div>
      </header>

      <Card>
        <form onSubmit={onSubmit} className="space-y-4" noValidate>
          {error && <ErrorBanner title="Couldn't create account" detail={error} />}
          <Input
            label="Name (optional)"
            type="text"
            autoComplete="name"
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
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
            autoComplete="new-password"
            required
            minLength={8}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            hint="At least 8 characters."
          />
          <Input
            label="Confirm password"
            type="password"
            autoComplete="new-password"
            required
            minLength={8}
            value={confirm}
            onChange={(e) => setConfirm(e.target.value)}
          />
          <Button type="submit" disabled={submitting} className="w-full">
            {submitting ? "Creating account…" : "Create account"}
          </Button>
        </form>
      </Card>

      <p className="text-center text-sm text-cocoa-700">
        Already have an account?{" "}
        <Link
          href="/login"
          className="font-medium text-brand-700 underline-offset-4 hover:underline"
        >
          Sign in
        </Link>
      </p>
    </div>
  );
}
