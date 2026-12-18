import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { AuthScreen } from "../components/AuthScreen";
import { request } from "../lib/apiCore";
import App from "../App";
import { api } from "../lib/api";

afterEach(() => {
  localStorage.clear();
  sessionStorage.clear();
  vi.restoreAllMocks();
});

it("scrubs legacy localStorage credentials and renders sign-in when server session is absent", async () => {
  localStorage.setItem(
    "energix_session",
    JSON.stringify({ token: "legacy-token", user: { id: "u1" } }),
  );
  vi.spyOn(api, "me").mockRejectedValue(new Error("Unauthorized"));
  vi.spyOn(api, "dbHealth").mockRejectedValue(new Error("API unavailable"));
  vi.spyOn(api, "historicalMetrics").mockRejectedValue(
    new Error("API unavailable"),
  );
  render(<App />);
  expect(
    await screen.findByRole("button", { name: "Access Live Platform" }),
  ).toBeInTheDocument();
  expect(localStorage.getItem("energix_session")).toBeNull();
  expect(await screen.findByText("API unavailable")).toBeInTheDocument();
});

it("clears and hides the password when switching to registration", () => {
  render(
    <AuthScreen
      dbStatus="checking"
      globalError={null}
      onAuthenticated={vi.fn()}
    />,
  );
  const field = screen.getByLabelText("Password");
  fireEvent.change(field, { target: { value: "example-password" } });
  fireEvent.click(screen.getByRole("button", { name: "Show password" }));
  expect(field).toHaveAttribute("type", "text");
  fireEvent.click(screen.getByRole("button", { name: "Create Organization" }));
  expect(screen.getByLabelText("Password")).toHaveAttribute("type", "password");
  expect(screen.getByLabelText("Password")).toHaveValue("");
  expect(screen.getByPlaceholderText("Organization name")).toBeRequired();
});

it("only signals session expiry on authenticated 401 responses", async () => {
  const expired = vi.fn();
  window.addEventListener("energix:expired", expired);
  try {
    vi.spyOn(globalThis, "fetch").mockImplementation(
      async () => new Response("{}", { status: 401 }),
    );
    await expect(
      request("/api/v1/auth/login", { method: "POST" }),
    ).rejects.toMatchObject({ status: 401 });
    expect(expired).not.toHaveBeenCalled();
    await expect(
      request("/api/v1/models", {}, "cookie:org:user"),
    ).rejects.toMatchObject({ status: 401 });
    expect(expired).toHaveBeenCalledOnce();
  } finally {
    window.removeEventListener("energix:expired", expired);
  }
});

it("protects a direct meter link while retaining the requested destination", async () => {
  const previous = window.location.href;
  window.history.replaceState({}, "", "/app/virtual-smart-meter");
  vi.spyOn(api, "me").mockRejectedValue(new Error("Unauthorized"));
  vi.spyOn(api, "dbHealth").mockRejectedValue(new Error("Offline"));
  vi.spyOn(api, "historicalMetrics").mockRejectedValue(new Error("Offline"));
  try {
    render(<App />);
    expect(
      await screen.findByRole("button", { name: "Access Live Platform" }),
    ).toBeInTheDocument();
    expect(window.location.pathname).toBe("/app/virtual-smart-meter");
  } finally {
    window.history.replaceState({}, "", previous);
  }
});
