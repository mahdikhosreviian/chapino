import { describe, expect, it } from "vitest";
import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "../App";
import { THEME_STORAGE_KEY } from "../theme/ThemeContext";
import { renderWithProviders } from "./utils";

describe("theme toggle", () => {
  it("defaults to light, toggles dark mode, and persists the choice", async () => {
    const user = userEvent.setup();
    renderWithProviders(<App />, { route: "/login" });

    expect(document.documentElement.dataset.theme).toBe("light");
    expect(screen.getByRole("button", { name: "فعال‌سازی تم تاریک" })).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "فعال‌سازی تم تاریک" }));

    expect(document.documentElement.dataset.theme).toBe("dark");
    expect(document.documentElement.style.colorScheme).toBe("dark");
    expect(window.localStorage.getItem(THEME_STORAGE_KEY)).toBe("dark");
    expect(screen.getByRole("button", { name: "فعال‌سازی تم روشن" })).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "فعال‌سازی تم روشن" }));

    expect(document.documentElement.dataset.theme).toBe("light");
    expect(window.localStorage.getItem(THEME_STORAGE_KEY)).toBe("light");
  });

  it("restores a saved dark theme on first render", () => {
    window.localStorage.setItem(THEME_STORAGE_KEY, "dark");

    renderWithProviders(<App />, { route: "/login" });

    expect(document.documentElement.dataset.theme).toBe("dark");
    expect(document.documentElement.style.colorScheme).toBe("dark");
    expect(screen.getByRole("button", { name: "فعال‌سازی تم روشن" })).toBeInTheDocument();
  });
});
