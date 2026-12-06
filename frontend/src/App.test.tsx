// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, test } from "vitest";
import App from "./App";

afterEach(cleanup);

test("disconnected workspace renders every Knowledge Base item without crashing", () => {
  render(<App />);
  expect(screen.getByLabelText("API key")).toBeTruthy();
  expect(screen.getByRole("button", { name: "From the Book" })).toBeTruthy();
  expect(screen.getByRole("button", { name: "API Explorer" })).toBeTruthy();
});
