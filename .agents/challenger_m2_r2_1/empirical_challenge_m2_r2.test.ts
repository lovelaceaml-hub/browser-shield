import { describe, it, expect, beforeAll, afterAll } from "vitest";
import { spawn, ChildProcess } from "child_process";
import fs from "fs";
import path from "path";
import os from "os";
import http from "http";
import { HelperDaemonClient } from "../../packages/daemon/src/client.js";

const TEST_PORT = 8780;
const DAEMON_URL = `http://127.0.0.1:${TEST_PORT}`;
const TMP_DIR = path.join(os.tmpdir(), `bs_challenger_test_${Date.now()}`);

const TEST_HTML_PORT = 8783;
const TEST_HTML_URL = `http://127.0.0.1:${TEST_HTML_PORT}/index.html`;

let daemonProcess: ChildProcess | null = null;
let htmlServer: http.Server | null = null;
let client: HelperDaemonClient;

beforeAll(async () => {
  fs.mkdirSync(TMP_DIR, { recursive: true });

  // Start local multi-page HTML server for deep crawl and edge-case testing
  htmlServer = http.createServer((req, res) => {
    const urlPath = req.url || "/";
    res.writeHead(200, { "Content-Type": "text/html; charset=utf-8" });

    if (urlPath === "/" || urlPath === "/index.html") {
      res.end(`
        <!DOCTYPE html>
        <html>
        <head><title>Root Crawl Target</title></head>
        <body>
          <a href="/page1">Relative Page 1</a>
          <a href="http://127.0.0.1:${TEST_HTML_PORT}/page2">Absolute Page 2</a>
          <A HREF="/page3">Uppercase Tag Page 3</A>
          <a href="  /page4  ">Whitespace Spaced Page 4</a>
          <a href="HTTP://127.0.0.1:${TEST_HTML_PORT}/page5">Uppercase Scheme Page 5</a>
          <a href="https://external.example.com/sub">External Domain</a>
          <a href="mailto:admin@example.com">Email Link</a>
          <a href="javascript:console.log(1)">JS Script Link</a>
          <a href="#section-anchor">Anchor Only</a>
        </body>
        </html>
      `);
    } else if (urlPath === "/page1") {
      res.end(`
        <html><body>
          <h1>Page 1</h1>
          <a href="/page1_child">Page 1 Child (Depth 2)</a>
          <a href="/index.html">Back to Root</a>
        </body></html>
      `);
    } else if (urlPath === "/page1_child") {
      res.end(`
        <html><body>
          <h1>Page 1 Child</h1>
          <a href="/page1_grandchild">Depth 3 Target</a>
        </body></html>
      `);
    } else if (urlPath === "/page2" || urlPath === "/page3" || urlPath === "/page4" || urlPath === "/page5") {
      res.end(`<html><body><h1>Subpage ${urlPath}</h1></body></html>`);
    } else {
      res.writeHead(404);
      res.end("Not Found");
    }
  });

  await new Promise<void>((resolve) => htmlServer!.listen(TEST_HTML_PORT, "127.0.0.1", resolve));

  const serverScript = path.resolve(__dirname, "../../apps/helper-daemon/server.py");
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

describe("CHALLENGER STRESS SUITE: /crawl Endpoint Verification", () => {
  it("Performs multi-depth crawling, href stripping, case-insensitive tag matching, and whitespace trimming", async () => {
    const res = await client.submitCrawl({
      url: TEST_HTML_URL,
      mode: "category",
      depth: 2
    });

    expect(res.id).toBeDefined();
    expect(res.status).toBe("queued");

    let job;
    for (let i = 0; i < 30; i++) {
      job = await client.getJob(res.id);
      if (job.status === "completed" || job.status === "failed") break;
      await new Promise((r) => setTimeout(r, 100));
    }

    expect(job!.status).toBe("completed");
    const links: string[] = job!.result.discovered_links;

    // Verify relative and absolute URL resolution
    expect(links).toContain(`http://127.0.0.1:${TEST_HTML_PORT}/page1`);
    expect(links).toContain(`http://127.0.0.1:${TEST_HTML_PORT}/page2`);

    // Verify uppercase HTML tag <A HREF="...">
    expect(links).toContain(`http://127.0.0.1:${TEST_HTML_PORT}/page3`);

    // Verify whitespace trimming in href="  /page4  "
    expect(links).toContain(`http://127.0.0.1:${TEST_HTML_PORT}/page4`);

    // Verify depth 2 recursive crawling (page1 -> page1_child)
    expect(links).toContain(`http://127.0.0.1:${TEST_HTML_PORT}/page1_child`);

    // Depth 3 target should NOT be reached when depth=2
    expect(links).not.toContain(`http://127.0.0.1:${TEST_HTML_PORT}/page1_grandchild`);

    // Verify filtering mailto:, javascript:, fragments
    expect(links.some((l) => l.startsWith("mailto:"))).toBe(false);
    expect(links.some((l) => l.startsWith("javascript:"))).toBe(false);
    expect(links.some((l) => l.includes("#section-anchor"))).toBe(false);
  });

  it("Handles unreachable or invalid crawl target URLs gracefully without daemon crash", async () => {
    const res = await client.submitCrawl({
      url: "http://127.0.0.1:59999/nonexistent",
      mode: "category",
      depth: 1
    });

    let job;
    for (let i = 0; i < 30; i++) {
      job = await client.getJob(res.id);
      if (job.status === "completed" || job.status === "failed") break;
      await new Promise((r) => setTimeout(r, 100));
    }

    // Should complete cleanly with empty discovered links list
    expect(job!.status).toBe("completed");
    expect(job!.discovered_links).toEqual([]);
  });
});

describe("CHALLENGER STRESS SUITE: GET /open Path Traversal Security", () => {
  const securityTestCases = [
    "/etc/passwd",
    "../../../../etc/passwd",
    "/tmp/../../../../etc/passwd",
    "/etc/hosts",
    "/var/log/system.log",
    "../../../../System/Library/CoreServices/Finder.app"
  ];

  for (const targetPath of securityTestCases) {
    it(`Rejects unauthorized target path '${targetPath}' with HTTP 403 Forbidden`, async () => {
      await new Promise<void>((resolve, reject) => {
        const req = http.request({
          hostname: "127.0.0.1",
          port: TEST_PORT,
          path: `/open?file=${encodeURIComponent(targetPath)}`,
          method: "GET"
        }, (res) => {
          try {
            expect(res.statusCode).toBe(403);
            let body = "";
            res.on("data", (c) => (body += c));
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
  }

  it("Rejects symlink path traversal inside allowed directory pointing to system file", async () => {
    const symlinkPath = path.join(TMP_DIR, "symlink_passwd");
    try {
      fs.symlinkSync("/etc/passwd", symlinkPath);
    } catch {
      // ignore if exists
    }

    await new Promise<void>((resolve, reject) => {
      const req = http.request({
        hostname: "127.0.0.1",
        port: TEST_PORT,
        path: `/open?file=${encodeURIComponent(symlinkPath)}`,
        method: "GET"
      }, (res) => {
        try {
          expect(res.statusCode).toBe(403);
          let body = "";
          res.on("data", (c) => (body += c));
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

  it("Returns HTTP 404 Not Found for non-existent target path inside allowed directory", async () => {
    const nonexistentPath = path.join(TMP_DIR, "nonexistent_file_999.txt");
    await new Promise<void>((resolve, reject) => {
      const req = http.request({
        hostname: "127.0.0.1",
        port: TEST_PORT,
        path: `/open?file=${encodeURIComponent(nonexistentPath)}`,
        method: "GET"
      }, (res) => {
        try {
          expect(res.statusCode).toBe(404);
          resolve();
        } catch (e) {
          reject(e);
        }
      });
      req.on("error", reject);
      req.end();
    });
  });
});

describe("CHALLENGER STRESS SUITE: POST Endpoints Invalid Payload Battery", () => {
  const invalidPayloads = [
    { name: "JSON Array", data: JSON.stringify(["invalid", "array"]) },
    { name: "JSON String", data: JSON.stringify("plain string payload") },
    { name: "JSON Number", data: JSON.stringify(12345) },
    { name: "JSON Boolean", data: JSON.stringify(true) },
    { name: "JSON Null", data: JSON.stringify(null) },
    { name: "Malformed Syntax", data: "{ invalid json syntax" }
  ];

  const endpoints = ["/transcribe", "/crawl", "/capture", "/compile"];

  for (const endpoint of endpoints) {
    for (const payloadItem of invalidPayloads) {
      it(`POST ${endpoint} rejects ${payloadItem.name} with HTTP 400 Bad Request`, async () => {
        await new Promise<void>((resolve, reject) => {
          const req = http.request({
            hostname: "127.0.0.1",
            port: TEST_PORT,
            path: endpoint,
            method: "POST",
            headers: {
              "Content-Type": "application/json",
              "Content-Length": Buffer.byteLength(payloadItem.data)
            }
          }, (res) => {
            try {
              expect(res.statusCode).toBe(400);
              let body = "";
              res.on("data", (c) => (body += c));
              res.on("end", () => {
                const parsed = JSON.parse(body);
                expect(parsed.ok).toBe(false);
                expect(parsed.error).toBeDefined();
                resolve();
              });
            } catch (e) {
              reject(e);
            }
          });
          req.on("error", reject);
          req.write(payloadItem.data);
          req.end();
        });
      });
    }
  }

  it("POST /capture rejects non-dictionary article_json parameter cleanly with HTTP 400", async () => {
    const payload = JSON.stringify({
      article_json: JSON.stringify(["array", "inside", "article_json"])
    });

    await new Promise<void>((resolve, reject) => {
      const req = http.request({
        hostname: "127.0.0.1",
        port: TEST_PORT,
        path: "/capture",
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "Content-Length": Buffer.byteLength(payload)
        }
      }, (res) => {
        try {
          expect(res.statusCode).toBe(400);
          let body = "";
          res.on("data", (c) => (body += c));
          res.on("end", () => {
            const parsed = JSON.parse(body);
            expect(parsed.ok).toBe(false);
            expect(parsed.error).toContain("article_json payload");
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

  it("POST /capture handles null fields safely without crashing server", async () => {
    const payload = JSON.stringify({
      title: null,
      url: "http://example.com"
    });

    await new Promise<void>((resolve, reject) => {
      const req = http.request({
        hostname: "127.0.0.1",
        port: TEST_PORT,
        path: "/capture",
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "Content-Length": Buffer.byteLength(payload)
        }
      }, (res) => {
        try {
          expect(res.statusCode).toBe(400);
          let body = "";
          res.on("data", (c) => (body += c));
          res.on("end", () => {
            const parsed = JSON.parse(body);
            expect(parsed.ok).toBe(false);
            expect(parsed.error).toBeDefined();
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

describe("CHALLENGER STRESS SUITE: Host Header DNS-Rebinding Security", () => {
  it("Rejects requests with unauthorized Host headers (e.g. evil.com)", async () => {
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
});
