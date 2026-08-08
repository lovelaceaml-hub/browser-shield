import { describe, it, expect, beforeAll, afterAll } from "vitest";
import { spawn, ChildProcess, execSync } from "child_process";
import fs from "fs";
import path from "path";
import os from "os";
import http from "http";
import net from "net";
import { HelperDaemonClient } from "../packages/daemon/src/client.js";

const TEST_PORT = 8770;
const DAEMON_URL = `http://127.0.0.1:${TEST_PORT}`;
const TMP_DIR = path.join(os.tmpdir(), `bs_m2_stress_${Date.now()}`);

let daemonProcess: ChildProcess | null = null;
let client: HelperDaemonClient;

function rawHttpRequest(options: {
  hostname?: string;
  port?: number;
  path?: string;
  method?: string;
  headers?: Record<string, string>;
  body?: string | Buffer;
}): Promise<{ statusCode: number; headers: http.IncomingHttpHeaders; body: string }> {
  return new Promise((resolve, reject) => {
    const bodyBuf = options.body ? (Buffer.isBuffer(options.body) ? options.body : Buffer.from(options.body)) : null;
    const reqHeaders: Record<string, string> = { ...(options.headers || {}) };
    if (bodyBuf && !Object.keys(reqHeaders).some(k => k.toLowerCase() === "content-length")) {
      reqHeaders["Content-Length"] = String(bodyBuf.length);
    }

    const req = http.request(
      {
        hostname: options.hostname || "127.0.0.1",
        port: options.port || TEST_PORT,
        path: options.path || "/",
        method: options.method || "GET",
        headers: reqHeaders
      },
      (res) => {
        let data = "";
        res.on("data", (chunk) => (data += chunk));
        res.on("end", () => {
          resolve({
            statusCode: res.statusCode || 0,
            headers: res.headers,
            body: data
          });
        });
      }
    );
    req.on("error", reject);
    if (bodyBuf) {
      req.write(bodyBuf);
    }
    req.end();
  });
}

function sendRawTcpData(data: string, port: number = TEST_PORT): Promise<string> {
  return new Promise((resolve, reject) => {
    const socket = new net.Socket();
    let response = "";
    socket.connect(port, "127.0.0.1", () => {
      socket.write(data);
    });
    socket.on("data", (chunk) => {
      response += chunk.toString();
    });
    socket.on("end", () => resolve(response));
    socket.on("error", (err) => resolve(`SOCKET_ERROR: ${err.message}`));
    setTimeout(() => {
      socket.destroy();
      resolve(response || "TIMEOUT");
    }, 1000);
  });
}

beforeAll(async () => {
  fs.mkdirSync(TMP_DIR, { recursive: true });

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
  if (fs.existsSync(TMP_DIR)) {
    fs.rmSync(TMP_DIR, { recursive: true, force: true });
  }
});

describe("Milestone M2 Empirical Adversarial Suite - Mac Helper Daemon & SDK", () => {

  describe("1. Concurrency & Stress Load Testing", () => {
    it("handles 30 concurrent GET /status requests without connection reset or thread exhaustion", async () => {
      const requests = Array.from({ length: 30 }).map(() => client.getStatus());
      const results = await Promise.allSettled(requests);
      const fulfilled = results.filter((r) => r.status === "fulfilled");
      expect(fulfilled.length).toBe(30);
    });

    it("handles concurrent /capture requests targeting the same output directory", async () => {
      const captureDir = path.join(TMP_DIR, "concurrent_captures");
      const requests = Array.from({ length: 10 }).map((_, idx) =>
        client.submitCapture({
          title: `Concurrent Article ${idx}`,
          url: `https://example.com/item-${idx}`,
          domain: "example.com",
          content: `<p>Content for item ${idx}</p>`,
          output_dir: captureDir
        })
      );
      const results = await Promise.allSettled(requests);
      const fulfilled = results.filter((r) => r.status === "fulfilled");
      expect(fulfilled.length).toBe(10);
    });

    it("evaluates server behavior under simultaneous /transcribe job submissions", async () => {
      const transcriptDir = path.join(TMP_DIR, "concurrent_transcripts");
      const requests = Array.from({ length: 5 }).map((_, idx) =>
        client.submitTranscribe({
          url: `mock_video_${idx}`,
          audio_only: true,
          output_dir: transcriptDir
        })
      );
      const results = await Promise.all(requests);
      expect(results.length).toBe(5);
      results.forEach((res) => {
        expect(res.id).toBeDefined();
        expect(res.status).toBe("queued");
      });
    });
  });

  describe("2. Payload Validation & Invalid JSON Stress Testing", () => {
    it("returns 400 Bad Request on syntactically malformed JSON body with Content-Length", async () => {
      const res = await rawHttpRequest({
        path: "/transcribe",
        method: "POST",
        headers: { "Content-Type": "application/json", Host: "127.0.0.1" },
        body: "{ malformed json: true, "
      });
      expect(res.statusCode).toBe(400);
      const parsed = JSON.parse(res.body);
      expect(parsed.ok).toBe(false);
      expect(parsed.error).toContain("Invalid JSON payload");
    });

    it("returns 400 Bad Request on non-dict JSON array payload", async () => {
      const res = await rawHttpRequest({
        path: "/transcribe",
        method: "POST",
        headers: { "Content-Type": "application/json", Host: "127.0.0.1" },
        body: JSON.stringify(["not", "an", "object"])
      });
      expect(res.statusCode).toBe(400);
      const parsed = JSON.parse(res.body);
      expect(parsed.ok).toBe(false);
      expect(parsed.error).toContain("Invalid JSON payload");
    });

    it("returns 400 Bad Request on POST /capture when article_json is an integer", async () => {
      const res = await rawHttpRequest({
        path: "/capture",
        method: "POST",
        headers: { "Content-Type": "application/json", Host: "127.0.0.1" },
        body: JSON.stringify({ article_json: 12345 })
      });
      expect(res.statusCode).toBe(400);
      const parsed = JSON.parse(res.body);
      expect(parsed.ok).toBe(false);
    });

    it("handles 400 Bad Request when POST /compile receives empty articles array", async () => {
      const res = await rawHttpRequest({
        path: "/compile",
        method: "POST",
        headers: { "Content-Type": "application/json", Host: "127.0.0.1" },
        body: JSON.stringify({ articles: [] })
      });
      const parsed = JSON.parse(res.body);
      expect(res.statusCode).toBe(400);
      expect(parsed.ok).toBe(false);
      expect(parsed.error).toContain("Missing articles array");
    });
  });

  describe("3. DNS Rebinding & Host Header Spoofing Security", () => {
    it("rejects unauthorized external Host header (evil.com)", async () => {
      const res = await rawHttpRequest({
        path: "/status",
        headers: { Host: "evil.com" }
      });
      expect(res.statusCode).toBe(403);
      expect(res.body).toContain("Forbidden");
    });

    it("rejects spoofed Host header containing 127.0.0.1 prefix (127.0.0.1.attacker.com)", async () => {
      const res = await rawHttpRequest({
        path: "/status",
        headers: { Host: "127.0.0.1.attacker.com" }
      });
      expect(res.statusCode).toBe(403);
    });

    it("rejects spoofed Host header with port attached to malicious domain (attacker.com:8765)", async () => {
      const res = await rawHttpRequest({
        path: "/status",
        headers: { Host: "attacker.com:8765" }
      });
      expect(res.statusCode).toBe(403);
    });

    it("allows standard valid Host headers (127.0.0.1, localhost, 127.0.0.1:8770, localhost:8770)", async () => {
      const hosts = ["127.0.0.1", "localhost", `127.0.0.1:${TEST_PORT}`, `localhost:${TEST_PORT}`];
      for (const h of hosts) {
        const res = await rawHttpRequest({
          path: "/status",
          headers: { Host: h }
        });
        expect(res.statusCode).toBe(200);
      }
    });

    it("rejects raw HTTP request with completely empty Host header", async () => {
      const rawRequest = `GET /status HTTP/1.1\r\nHost: \r\nConnection: close\r\n\r\n`;
      const response = await sendRawTcpData(rawRequest);
      expect(response).toContain("403 Forbidden");
    });
  });

  describe("4. File Path Security & Nonexistent File Access", () => {
    it("returns 404 for nonexistent file query on GET /open", async () => {
      const res = await rawHttpRequest({
        path: `/open?file=${encodeURIComponent("/nonexistent/file/path/foo.docx")}`,
        headers: { Host: "127.0.0.1" }
      });
      expect(res.statusCode).toBe(404);
      const parsed = JSON.parse(res.body);
      expect(parsed.ok).toBe(false);
      expect(parsed.error).toContain("File or directory not found");
    });

    it("returns 404 for nonexistent job id query on GET /open", async () => {
      const res = await rawHttpRequest({
        path: "/open?job=nonexistent_job_12345",
        headers: { Host: "127.0.0.1" }
      });
      expect(res.statusCode).toBe(404);
    });

    it("rejects arbitrary system file path exposure via GET /open (/etc/passwd)", async () => {
      const res = await rawHttpRequest({
        path: `/open?file=${encodeURIComponent("/etc/passwd")}`,
        headers: { Host: "127.0.0.1" }
      });
      expect(res.statusCode).toBe(403);
      const parsed = JSON.parse(res.body);
      expect(parsed.ok).toBe(false);
      expect(parsed.error).toContain("Forbidden");
    });
  });

  describe("5. Malformed URLs & Input Parameter Boundary Checks", () => {
    it("handles POST /transcribe missing url parameter", async () => {
      const res = await rawHttpRequest({
        path: "/transcribe",
        method: "POST",
        headers: { "Content-Type": "application/json", Host: "127.0.0.1" },
        body: JSON.stringify({ audio_only: true })
      });
      expect(res.statusCode).toBe(400);
      expect(JSON.parse(res.body).error).toContain("Missing required parameter: url");
    });

    it("handles non-HTTP/HTTPS URLs in POST /crawl safely", async () => {
      const res = await client.submitCrawl({
        url: "javascript:alert(1)",
        mode: "category",
        depth: 1
      });
      expect(res.id).toBeDefined();
      expect(res.status).toBe("queued");
    });

    it("sanitizes extreme filenames in POST /capture", async () => {
      const captureDir = path.join(TMP_DIR, "sanitization_test");
      const res = await client.submitCapture({
        title: "../../../../../etc/malicious_title",
        url: "https://example.com/test",
        content: "test",
        output_dir: captureDir
      });
      expect(res.ok).toBe(true);
      expect(res.md_path).not.toContain("/etc/malicious_title");
      expect(fs.existsSync(res.md_path)).toBe(true);
    });
  });

  describe("6. Daemon State & Restart Behavior", () => {
    it("evaluates state persistence loss on daemon process restart", async () => {
      const port = 8771;
      const serverScript = path.resolve(__dirname, "../apps/helper-daemon/server.py");
      let proc = spawn("python3", [serverScript, "--port", String(port)], {
        env: { ...process.env, MOCK_WHISPER: "1" },
        stdio: "pipe"
      });

      for (let i = 0; i < 30; i++) {
        try {
          const res = await fetch(`http://127.0.0.1:${port}/status`);
          if (res.ok) break;
        } catch {
          await new Promise((r) => setTimeout(r, 100));
        }
      }

      const client2 = new HelperDaemonClient(`http://127.0.0.1:${port}`);
      const job = await client2.submitCrawl({ url: "https://example.com" });
      expect(job.id).toBeDefined();

      const jobsBefore = await client2.getJobs();
      expect(jobsBefore.jobs.some((j) => j.id === job.id)).toBe(true);

      proc.kill("SIGTERM");
      await new Promise((r) => setTimeout(r, 500));

      proc = spawn("python3", [serverScript, "--port", String(port)], {
        env: { ...process.env, MOCK_WHISPER: "1" },
        stdio: "pipe"
      });

      for (let i = 0; i < 30; i++) {
        try {
          const res = await fetch(`http://127.0.0.1:${port}/status`);
          if (res.ok) break;
        } catch {
          await new Promise((r) => setTimeout(r, 100));
        }
      }

      const jobsAfter = await client2.getJobs();
      expect(jobsAfter.jobs.length).toBe(0);

      proc.kill("SIGTERM");
    });
  });
});
