import { describe, expect, it } from "vitest";
import { parseTheme, themeCookie } from "@/lib/theme";

describe("appearance preference", () => {
  it("accepts the two themes and falls back to light for missing or invalid values", () => {
    expect(parseTheme("light")).toBe("light");
    expect(parseTheme("dark")).toBe("dark");
    expect(parseTheme(undefined)).toBe("light");
    expect(parseTheme("unexpected")).toBe("light");
  });

  it("persists the selected theme for the whole site", () => {
    expect(themeCookie("dark")).toBe("appearance=dark; Path=/; Max-Age=31536000; SameSite=Lax");
    expect(themeCookie("light")).toBe("appearance=light; Path=/; Max-Age=31536000; SameSite=Lax");
  });
});
