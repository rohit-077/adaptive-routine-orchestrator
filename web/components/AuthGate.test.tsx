import { render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi, beforeEach } from "vitest";
import { AuthGate } from "./AuthGate";

const replace = vi.fn();
let pathname = "/today";
let token: string | undefined;

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace }),
  usePathname: () => pathname,
}));

vi.mock("../lib/api", () => ({
  getToken: () => token,
}));

describe("AuthGate", () => {
  beforeEach(() => {
    replace.mockClear();
    token = undefined;
    pathname = "/today";
  });

  it("redirects to /login when there's no token on a protected route", async () => {
    render(<AuthGate>protected content</AuthGate>);
    await waitFor(() => expect(replace).toHaveBeenCalledWith("/login"));
    expect(screen.queryByText("protected content")).not.toBeInTheDocument();
  });

  it("redirects logged-in users away from /login to /today", async () => {
    pathname = "/login";
    token = "a-valid-looking-token";
    render(<AuthGate>login form</AuthGate>);
    await waitFor(() => expect(replace).toHaveBeenCalledWith("/today"));
  });

  it("renders children on a protected route once a token is present", async () => {
    token = "a-valid-looking-token";
    render(<AuthGate>protected content</AuthGate>);
    await waitFor(() => expect(screen.getByText("protected content")).toBeInTheDocument());
    expect(replace).not.toHaveBeenCalled();
  });

  it("renders an unauthenticated visitor's /login page without redirecting", async () => {
    pathname = "/login";
    render(<AuthGate>login form</AuthGate>);
    await waitFor(() => expect(screen.getByText("login form")).toBeInTheDocument());
    expect(replace).not.toHaveBeenCalled();
  });

  it("renders the marketing root immediately with no loading flash", () => {
    pathname = "/";
    render(<AuthGate>landing page</AuthGate>);
    // No `await` — this must be true on the very first render, not after
    // the effect runs, since MARKETING_PATHS starts `ready` as true.
    expect(screen.getByText("landing page")).toBeInTheDocument();
  });
});
