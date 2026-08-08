import { describe, it, expect, beforeAll, afterAll } from "vitest";
import { spawn, ChildProcess, execSync } from "child_process";
import fs from "fs";
import path from "path";
import os from "os";
import http from "http";
import { HelperDaemonClient } from "../packages/daemon/src/client.js";

const TEST_PORT = 8769;
const DAEMON_URL = `http://127.0.0.1:${TEST_PORT}`;
const TMP_DIR = path.join(os.tmpdir(), `bs_daemon_test_${Date.now()}`);

const TEST_HTML_PORT = 8772;
const TEST_HTML_URL = `http://127.0.0.1:${TEST_HTML_PORT}/index.html`;

let daemonProcess: ChildProcess | null = null;
let htmlServer: http.Server | null = null;
let client: HelperDaemonClient;

beforeAll(async () => {
  fs.mkdirSync(TMP_DIR, { recursive: true });

  // Start local HTML test server for crawl testing
  htmlServer = http.createServer((req, res) => {
    if (req.url === "/index.html" || req.url === "/") {
      res.writeHead(200, { "Content-Type": "text/html; charset=utf-8" });
      res.end(`
        <!DOCTYPE html>
        <html>
        <head><title>Test Crawl Portal</title></head>
        <body>
          <h1>Browser Shield Crawl Test</h1>
          <a href="/article/1">Article 1</a>
          <a href="/article/2">Article 2</a>
          <a href="https://example.com/external">External Link</a>
          <a href="#fragment-only">Fragment Only</a>
          <a href="mailto:test@example.com">Email Contact</a>
          <a href="javascript:void(0)">JS Link</a>
        </body>
        </html>
      `);
    } else if (req.url?.startsWith("/article/")) {
      res.writeHead(200, { "Content-Type": "text/html; charset=utf-8" });
      res.end(`<html><body><h2>Article Page</h2><a href="/index.html">Back Home</a></body></html>`);
    } else {
      res.writeHead(404);
      res.end();
    }
  });
  await new Promise<void>((resolve) => htmlServer!.listen(TEST_HTML_PORT, "127.0.0.1", resolve));

  const serverScript = path.resolve(__dirname, "../apps/helper-daemon/server.py");
  daemonProcess = spawn("python3", [serverScript, "--port", String(TEST_PORT)], {
    env: { ...process.env, MOCK_WHISPER: "1" },
    stdio: "pipe"
  });

  for (let i = 0; i < 30; i++) {
    try {
      const res = await fetch(`${DAEMON_URL}/status`);
      if (res.ok) break;
    } catch {
      await new Promise((r) => setTimeout(r, 100));
    }
  }

  client = new HelperDaemonClient(DAEMON_URL);
});

afterAll(() => {
  if (daemonProcess) {
    daemonProcess.kill("SIGTERM");
  }
  if (htmlServer) {
    htmlServer.close();
  }
  if (fs.existsSync(TMP_DIR)) {
    fs.rmSync(TMP_DIR, { recursive: true, force: true });
  }
});

describe("Mac Helper Daemon HTTP Server & Security", () => {
  it("GET /status returns daemon health and version 2.0.0", async () => {
    const status = await client.getStatus();
    expect(status.ok).toBe(true);
    expect(status.version).toBe("2.0.0");
    expect(status.daemon).toBe("BrowserShieldHelper");
    expect(typeof status.activeJobs).toBe("number");
  });

  it("Enforces DNS-rebinding security via Host header verification", async () => {
    const status = await client.getStatus();
    expect(status.ok).toBe(true);

    await new Promise<void>((resolve, reject) => {
      const req = http.request({
        hostname: "127.0.0.1",
        port: TEST_PORT,
        path: "/status",
        method: "GET",
        headers: { Host: "evil.com" }
      }, (res) => {
        try {
          expect(res.statusCode).toBe(403);
          resolve();
        } catch (e) {
          reject(e);
        }
      });
      req.on("error", reject);
      req.end();
    });
  });

  it("Restricts GET /open to authorized directories and rejects /etc/passwd with 403 Forbidden", async () => {
    await new Promise<void>((resolve, reject) => {
      const req = http.request({
        hostname: "127.0.0.1",
        port: TEST_PORT,
        path: `/open?file=${encodeURIComponent("/etc/passwd")}`,
        method: "GET"
      }, (res) => {
        try {
          expect(res.statusCode).toBe(403);
          let body = "";
          res.on("data", (chunk) => (body += chunk));
          res.on("end", () => {
            const parsed = JSON.parse(body);
            expect(parsed.ok).toBe(false);
            expect(parsed.error).toContain("Forbidden");
            resolve();
          });
        } catch (e) {
          reject(e);
        }
      });
      req.on("error", reject);
      req.end();
    });
  });

  it("Returns HTTP 400 Bad Request on non-dict or malformed JSON payloads", async () => {
    await new Promise<void>((resolve, reject) => {
      const payload = JSON.stringify(["invalid", "payload", "array"]);
      const req = http.request({
        hostname: "127.0.0.1",
        port: TEST_PORT,
        path: "/transcribe",
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "Content-Length": Buffer.byteLength(payload)
        }
      }, (res) => {
        try {
          expect(res.statusCode).toBe(400);
          let body = "";
          res.on("data", (chunk) => (body += chunk));
          res.on("end", () => {
            const parsed = JSON.parse(body);
            expect(parsed.ok).toBe(false);
            expect(parsed.error).toContain("Invalid JSON payload");
            resolve();
          });
        } catch (e) {
          reject(e);
        }
      });
      req.on("error", reject);
      req.write(payload);
      req.end();
    });
  });
});

describe("Article Capture & Master Volume Compiler", () => {
  it("POST /capture generates .md and .docx in target directory", async () => {
    const captureDir = path.join(TMP_DIR, "captures");
    const payload = {
      title: "Empirical sovereignty in macOS browser automation",
      url: "https://example.com/sovereignty",
      domain: "example.com",
      capturedAt: "2026-08-07 20:00:00",
      content_html: "<h2>Abstract</h2><p>This article details web sovereignty principles.</p>",
      output_dir: captureDir
    };

    const res = await client.submitCapture(payload);
    expect(res.ok).toBe(true);
    expect(res.title).toBe("Empirical sovereignty in macOS browser automation");
    expect(fs.existsSync(res.md_path)).toBe(true);
    expect(fs.existsSync(res.docx_path)).toBe(true);

    const mdContent = fs.readFileSync(res.md_path, "utf-8");
    expect(mdContent).toContain("# Empirical sovereignty");
    expect(mdContent).toContain("https://example.com/sovereignty");

    const docxStat = fs.statSync(res.docx_path);
    expect(docxStat.size).toBeGreaterThan(500);
  });

  it("POST /compile compiles multi-article Master Volume handbook .docx", async () => {
    const compileDir = path.join(TMP_DIR, "compiled");
    const articles = [
      {
        title: "Chapter 1: Principles of Web Sovereignty",
        url: "https://example.com/ch1",
        domain: "example.com",
        capturedAt: "2026-08-07 10:00:00",
        content: "<h2>Chapter 1 Overview</h2><p>First chapter body text.</p>"
      },
      {
        title: "Chapter 2: Mac Daemon Architecture",
        url: "https://example.com/ch2",
        domain: "example.com",
        capturedAt: "2026-08-07 11:00:00",
        content: "<h2>Chapter 2 Overview</h2><p>Second chapter body text.</p>"
      }
    ];

    const res = await client.submitCompile({
      title: "Master Sovereignty Handbook",
      subtitle: "Compiled Research Edition",
      articles,
      output_dir: compileDir
    });

    expect(res.ok).toBe(true);
    expect(res.articles_compiled).toBe(2);
    expect(fs.existsSync(res.handbook_path)).toBe(true);

    const stat = fs.statSync(res.handbook_path);
    expect(stat.size).toBeGreaterThan(1000);
  });
});

describe("Video Transcriber & Web Crawler Queues", () => {
  it("POST /transcribe enqueues job and generates dual transcript files", async () => {
    const transcriptDir = path.join(TMP_DIR, "transcripts");
    const res = await client.submitTranscribe({
      url: "mock",
      audio_only: true,
      output_dir: transcriptDir
    });

    expect(res.id).toBeDefined();
    expect(res.status).toBe("queued");

    let completedJob;
    for (let i = 0; i < 30; i++) {
      completedJob = await client.getJob(res.id);
      if (completedJob.status === "completed" || completedJob.status === "failed") {
        break;
      }
      await new Promise((r) => setTimeout(r, 100));
    }

    expect(completedJob).toBeDefined();
    expect(completedJob!.status).toBe("completed");
    expect(completedJob!.progress).toBe(100);
    expect(completedJob!.result).toBeDefined();

    const result = completedJob!.result;
    expect(fs.existsSync(result.timestamped_docx)).toBe(true);
    expect(fs.existsSync(result.clean_docx)).toBe(true);
    expect(fs.existsSync(result.clean_md)).toBe(true);

    const cleanMdText = fs.readFileSync(result.clean_md, "utf-8");
    expect(cleanMdText).toContain("# Mock Test Video Transcript");
    expect(cleanMdText).not.toContain("Thank you for watching!");
    expect(cleanMdText).not.toContain("Subtitles by Amara.org");
  });

  it("POST /crawl performs authentic HTTP GET link extraction from HTML server fixture", async () => {
    const res = await client.submitCrawl({
      url: TEST_HTML_URL,
      mode: "category",
      depth: 1
    });

    expect(res.id).toBeDefined();
    expect(res.status).toBe("queued");

    let completedJob;
    for (let i = 0; i < 30; i++) {
      completedJob = await client.getJob(res.id);
      if (completedJob.status === "completed" || completedJob.status === "failed") break;
      await new Promise((r) => setTimeout(r, 100));
    }

    expect(completedJob!.status).toBe("completed");
    const links: string[] = completedJob!.result.discovered_links;
    expect(links.length).toBeGreaterThan(0);

    // Verify real link extraction results
    expect(links).toContain(`http://127.0.0.1:${TEST_HTML_PORT}/article/1`);
    expect(links).toContain(`http://127.0.0.1:${TEST_HTML_PORT}/article/2`);
    expect(links).toContain("https://example.com/external");

    // Verify filtering out non-HTTP links, fragments, javascript
    expect(links.some((l) => l.includes("mailto:"))).toBe(false);
    expect(links.some((l) => l.includes("javascript:"))).toBe(false);
    expect(links.some((l) => l.includes("#section_"))).toBe(false); // No synthetic facade links!
  });

  it("GET /jobs lists active and completed jobs", async () => {
    const jobsRes = await client.getJobs();
    expect(Array.isArray(jobsRes.jobs)).toBe(true);
    expect(jobsRes.jobs.length).toBeGreaterThanOrEqual(2);
  });

  it("GET /documents lists generated documents", async () => {
    const docsRes = await client.getDocuments();
    expect(Array.isArray(docsRes.documents)).toBe(true);
  });
});

describe("Python CLI Scripts Direct Execution", () => {
  it("cleaner.py removes hallucinations, fillers, and deduplicates sentences", () => {
    const script = path.resolve(__dirname, "../apps/macos-container/scripts/cleaner.py");
    const scriptDir = path.dirname(script);
    const oneLineCode = `import sys; sys.path.insert(0, '${scriptDir}'); import cleaner; text = 'Um, you know, this is a test sentence. This is a test sentence. Thank you for watching!'; print('CLEANED:' + cleaner.clean_text(text))`;

    const output = execSync(`python3 -c ${JSON.stringify(oneLineCode)}`, {
      encoding: "utf-8"
    });

    expect(output).toContain("CLEANED:this is a test sentence.");
    expect(output).not.toContain("Um");
    expect(output).not.toContain("you know");
    expect(output).not.toContain("Thank you for watching");
  });

  it("build_master_volume.py CLI compiles handbook from JSON", () => {
    const script = path.resolve(__dirname, "../apps/macos-container/scripts/build_master_volume.py");
    const jsonPath = path.join(TMP_DIR, "input_articles.json");
    const outDocxPath = path.join(TMP_DIR, "cli_handbook.docx");

    const articlesData = [
      {
        title: "CLI Handbook Article 1",
        url: "https://example.com/cli1",
        domain: "example.com",
        capturedAt: "2026-08-07",
        content: "<p>CLI article 1 content</p>"
      }
    ];

    fs.writeFileSync(jsonPath, JSON.stringify(articlesData), "utf-8");

    execSync(`python3 ${script} --input ${jsonPath} --output ${outDocxPath}`, {
      encoding: "utf-8"
    });

    expect(fs.existsSync(outDocxPath)).toBe(true);
    const stat = fs.statSync(outDocxPath);
    expect(stat.size).toBeGreaterThan(1000);
  });

  it("transcriber_pipeline.py CLI runs mock pipeline and outputs dual docx files", () => {
    const script = path.resolve(__dirname, "../apps/macos-container/scripts/transcriber_pipeline.py");
    const outDir = path.join(TMP_DIR, "cli_transcripts");

    execSync(`python3 ${script} mock --out ${outDir}`, {
      env: { ...process.env, MOCK_WHISPER: "1" },
      encoding: "utf-8"
    });

    expect(fs.existsSync(outDir)).toBe(true);
    const files = fs.readdirSync(outDir);
    expect(files.some((f) => f.endsWith("_timestamped.docx"))).toBe(true);
    expect(files.some((f) => f.endsWith("_clean.docx"))).toBe(true);
    expect(files.some((f) => f.endsWith("_clean.md"))).toBe(true);
  });
});
