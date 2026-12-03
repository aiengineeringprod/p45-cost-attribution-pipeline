/** @vitest-environment jsdom */
import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test } from "vitest";
import Quiz, { TRACKS, scoreAnswers } from "./Quiz";
import { quizzes } from "./knowledge-data";

afterEach(cleanup);

const letter = (index: number) => String.fromCharCode(65 + index);

test("provides at least four tracks with at least seven well-formed questions each", () => {
  expect(TRACKS.length).toBeGreaterThanOrEqual(4);
  for (const track of TRACKS) {
    expect(quizzes[track].length, track).toBeGreaterThanOrEqual(7);
    for (const question of quizzes[track]) {
      expect(question.options.length).toBeGreaterThanOrEqual(3);
      expect(question.correct).toBeGreaterThanOrEqual(0);
      expect(question.correct).toBeLessThan(question.options.length);
      expect(question.explanation.length).toBeGreaterThan(20);
    }
  }
});

test("scoring credits only exact matches with the correct index", () => {
  const questions = [{ correct: 1 }, { correct: 0 }, { correct: 2 }];
  expect(scoreAnswers(questions, { 0: 1, 1: 1, 2: 2 })).toBe(2);
  expect(scoreAnswers(questions, {})).toBe(0);
});

test("requires every answer, grades the selected track, and resets on track change", async () => {
  const user = userEvent.setup();
  render(<Quiz />);
  const first = TRACKS[0];
  const grade = screen.getByRole("button", { name: "Check all 7 answers" });
  expect(grade.hasAttribute("disabled")).toBe(true);
  for (const question of quizzes[first]) {
    const card = screen.getByText(question.prompt).closest("article") as HTMLElement;
    await user.click(within(card).getByRole("button", { name: new RegExp(`^${letter(question.correct)}\\b`) }));
  }
  expect(grade.hasAttribute("disabled")).toBe(false);
  await user.click(grade);
  expect(screen.getByRole("status").textContent).toContain("7 / 7 correct");
  await user.click(screen.getByRole("button", { name: TRACKS[1] }));
  expect(screen.queryByRole("status")).toBeNull();
  expect(screen.getByRole("button", { name: "Check all 7 answers" }).hasAttribute("disabled")).toBe(true);
});

test("does not grant credit for an incorrect answer", async () => {
  const user = userEvent.setup();
  render(<Quiz />);
  const track = TRACKS[TRACKS.length - 1];
  await user.click(screen.getByRole("button", { name: track }));
  for (const question of quizzes[track]) {
    const card = screen.getByText(question.prompt).closest("article") as HTMLElement;
    const wrong = question.options.findIndex((_, index) => index !== question.correct);
    await user.click(within(card).getByRole("button", { name: new RegExp(`^${letter(wrong)}\\b`) }));
  }
  await user.click(screen.getByRole("button", { name: "Check all 7 answers" }));
  expect(screen.getByRole("status").textContent).toContain("0 / 7 correct");
});
