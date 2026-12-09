import { describe, it, expect } from "vitest";
import { execSync } from "child_process";
import path from "path";
import fs from "fs";

// Characterization scripts (moved from the deleted .agents/challenger_m2_2 folder).
const STRESS_DIR = path.resolve(__dirname, "stress");

describe("Milestone M2.2 Empirical Adversarial Suite — Transcriber, Cleaner & Master Compiler", () => {
  it("executes Whisper cleaner stress test battery and captures empirical failure modes", () => {
    const scriptPath = path.join(STRESS_DIR, "test_cleaner_stress.py");
    expect(fs.existsSync(scriptPath)).toBe(true);

    let output = "";
    try {
      output = execSync(`python3 "${scriptPath}"`, { encoding: "utf-8" });
    } catch (e: any) {
      output = e.stdout || e.message;
    }

    expect(output).toContain("=== RUNNING WHISPER CLEANER STRESS TESTS ===");
    // Empirical verification of failure modes
    expect(output).toContain("[PASS] Hallucination Over-matching Truncation");
    expect(output).toContain("[FAIL] Repetition Loop Detection (1-sent vs 2-sent loop)");
    expect(output).toContain("[FAIL] Repetition Without Punctuation");
  });

  it("executes Master Volume Handbook compiler stress test battery and captures empirical failure modes", () => {
    const scriptPath = path.join(STRESS_DIR, "test_compiler_stress.py");
    expect(fs.existsSync(scriptPath)).toBe(true);

    let output = "";
    try {
      output = execSync(`python3 "${scriptPath}"`, { encoding: "utf-8" });
    } catch (e: any) {
      output = e.stdout || e.message;
    }

    expect(output).toContain("=== RUNNING MASTER VOLUME COMPILER STRESS TESTS ===");
    // Empirical verification of failure modes
    expect(output).toContain("[FAIL] Non-Dict Article Items");
    expect(output).toContain("[PASS] Illegal XML Control Characters");
    expect(output).toContain("[FAIL] Nested HTML Container Parsing (div/article)");
  });

  it("executes Video Transcriber Pipeline stress test battery and captures empirical failure modes", () => {
    const scriptPath = path.join(STRESS_DIR, "test_transcriber_pipeline_stress.py");
    expect(fs.existsSync(scriptPath)).toBe(true);

    let output = "";
    try {
      output = execSync(`python3 "${scriptPath}"`, { encoding: "utf-8" });
    } catch (e: any) {
      output = e.stdout || e.message;
    }

    expect(output).toContain("=== RUNNING TRANSCRIBER PIPELINE STRESS TESTS ===");
    // Empirical verification of failure modes
    expect(output).toContain("[FAIL] Sanitize Extremely Long Title Filename");
  });
});
