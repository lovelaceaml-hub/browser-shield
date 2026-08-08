/**
 * Browser Shield Mac Helper Daemon Client Library
 * Provides type-safe client methods for communicating with http://127.0.0.1:8765.
 */

export interface DaemonStatusResponse {
  ok: boolean;
  version: string;
  daemon: string;
  activeJobs: number;
}

export interface TranscribePayload {
  url: string;
  audio_only?: boolean;
  language?: string;
  output_dir?: string;
}

export interface CrawlPayload {
  url: string;
  mode?: 'category' | 'links' | 'domain';
  depth?: number;
}

export interface CapturePayload {
  article_json?: any;
  title?: string;
  url?: string;
  domain?: string;
  content?: string;
  content_html?: string;
  capturedAt?: string;
  output_dir?: string;
}

export interface CompilePayload {
  articles?: any[];
  articles_json?: any;
  title?: string;
  subtitle?: string;
  output_dir?: string;
}

export interface DaemonJob {
  id: string;
  type: string;
  status: 'queued' | 'running' | 'completed' | 'failed';
  progress: number;
  detail: string;
  error?: string | null;
  created: string;
  result?: any;
  main_file?: string;
}

export interface DaemonDocument {
  title: string;
  path: string;
  size: number;
  modifiedAt: string;
  category: 'captures' | 'transcripts';
}

export class HelperDaemonClient {
  private baseUrl: string;

  constructor(baseUrl: string = "http://127.0.0.1:8765") {
    this.baseUrl = baseUrl.replace(/\/+$/, "");
  }

  async getStatus(): Promise<DaemonStatusResponse> {
    const res = await fetch(`${this.baseUrl}/status`);
    if (!res.ok) throw new Error(`HTTP error status ${res.status}`);
    return await res.json();
  }

  async submitTranscribe(payload: TranscribePayload): Promise<{ id: string; status: string; title: string; message: string }> {
    const res = await fetch(`${this.baseUrl}/transcribe`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    });
    if (!res.ok) throw new Error(`HTTP error status ${res.status}`);
    return await res.json();
  }

  async submitCrawl(payload: CrawlPayload): Promise<{ id: string; status: string; discovered_links: string[]; message: string }> {
    const res = await fetch(`${this.baseUrl}/crawl`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    });
    if (!res.ok) throw new Error(`HTTP error status ${res.status}`);
    return await res.json();
  }

  async submitCapture(payload: CapturePayload): Promise<{ ok: boolean; title: string; docx_path: string; md_path: string }> {
    const res = await fetch(`${this.baseUrl}/capture`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    });
    if (!res.ok) throw new Error(`HTTP error status ${res.status}`);
    return await res.json();
  }

  async submitCompile(payload: CompilePayload): Promise<{ ok: boolean; handbook_path: string; articles_compiled: number }> {
    const res = await fetch(`${this.baseUrl}/compile`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    });
    if (!res.ok) throw new Error(`HTTP error status ${res.status}`);
    return await res.json();
  }

  async getJobs(typeFilter?: string): Promise<{ jobs: DaemonJob[] }> {
    const url = typeFilter ? `${this.baseUrl}/jobs?type=${typeFilter}` : `${this.baseUrl}/jobs`;
    const res = await fetch(url);
    if (!res.ok) throw new Error(`HTTP error status ${res.status}`);
    return await res.json();
  }

  async getJob(id: string): Promise<DaemonJob> {
    const res = await fetch(`${this.baseUrl}/jobs/${id}`);
    if (!res.ok) throw new Error(`HTTP error status ${res.status}`);
    return await res.json();
  }

  async getDocuments(category?: 'captures' | 'transcripts'): Promise<{ documents: DaemonDocument[] }> {
    const url = category ? `${this.baseUrl}/documents?category=${category}` : `${this.baseUrl}/documents`;
    const res = await fetch(url);
    if (!res.ok) throw new Error(`HTTP error status ${res.status}`);
    return await res.json();
  }

  async openDocument(fileOrJob: { file?: string; job?: string }): Promise<{ ok: boolean; path: string }> {
    const query = fileOrJob.file ? `file=${encodeURIComponent(fileOrJob.file)}` : `job=${encodeURIComponent(fileOrJob.job!)}`;
    const res = await fetch(`${this.baseUrl}/open?${query}`);
    if (!res.ok) throw new Error(`HTTP error status ${res.status}`);
    return await res.json();
  }
}
