import { CrawlJob, CrawlItem, CrawlStatus } from './types';

const STORAGE_KEY = 'browser_shield_crawl_jobs';

// Memory storage fallback for non-extension environments (e.g. Vitest node context)
let inMemoryStorage: Record<string, any> = {};

async function getStorageData(key: string): Promise<any> {
  if (typeof chrome !== 'undefined' && chrome.storage && chrome.storage.local) {
    return new Promise((resolve) => {
      chrome.storage.local.get([key], (result) => {
        resolve(result[key]);
      });
    });
  }
  if (typeof localStorage !== 'undefined') {
    try {
      const raw = localStorage.getItem(key);
      return raw ? JSON.parse(raw) : undefined;
    } catch {
      return inMemoryStorage[key];
    }
  }
  return inMemoryStorage[key];
}

async function setStorageData(key: string, data: any): Promise<void> {
  inMemoryStorage[key] = data;
  if (typeof chrome !== 'undefined' && chrome.storage && chrome.storage.local) {
    return new Promise((resolve) => {
      chrome.storage.local.set({ [key]: data }, () => {
        resolve();
      });
    });
  }
  if (typeof localStorage !== 'undefined') {
    try {
      localStorage.setItem(key, JSON.stringify(data));
    } catch {}
  }
}

export class CrawlQueue {
  private jobs: CrawlJob[] = [];

  constructor(initialJobs?: CrawlJob[]) {
    if (initialJobs) {
      this.jobs = [...initialJobs];
    }
  }

  public async load(): Promise<CrawlJob[]> {
    const data = await getStorageData(STORAGE_KEY);
    if (Array.isArray(data)) {
      this.jobs = data;
    }
    return this.jobs;
  }

  public async save(): Promise<void> {
    await setStorageData(STORAGE_KEY, this.jobs);
  }

  public getAllJobs(): CrawlJob[] {
    return this.jobs;
  }

  public getJob(id: string): CrawlJob | undefined {
    return this.jobs.find((j) => j.id === id);
  }

  public async addJob(job: CrawlJob): Promise<void> {
    const existingIndex = this.jobs.findIndex((j) => j.id === job.id);
    if (existingIndex >= 0) {
      this.jobs[existingIndex] = job;
    } else {
      this.jobs.push(job);
    }
    await this.save();
  }

  public async removeJob(id: string): Promise<boolean> {
    const initialLen = this.jobs.length;
    this.jobs = this.jobs.filter((j) => j.id !== id);
    if (this.jobs.length !== initialLen) {
      await this.save();
      return true;
    }
    return false;
  }

  public async clear(): Promise<void> {
    this.jobs = [];
    await this.save();
  }

  public async updateJobStatus(jobId: string, status: CrawlStatus, error?: string): Promise<boolean> {
    const job = this.getJob(jobId);
    if (!job) return false;

    job.status = status;
    if (error) {
      job.error = error;
    }
    await this.save();
    return true;
  }

  public async updateItemStatus(
    jobId: string,
    itemId: string,
    status: CrawlStatus,
    extractedContent?: any,
    error?: string
  ): Promise<boolean> {
    const job = this.getJob(jobId);
    if (!job) return false;

    const item = job.items.find((it) => it.id === itemId);
    if (!item) return false;

    item.status = status;
    if (extractedContent) {
      item.extractedContent = extractedContent;
    }
    if (error) {
      item.error = error;
    }

    // Auto-update job status based on items
    this.recalculateJobStatus(job);

    await this.save();
    return true;
  }

  public getNextPendingItem(): { job: CrawlJob; item: CrawlItem } | null {
    for (const job of this.jobs) {
      if (job.status === 'completed' || job.status === 'failed') continue;

      const pendingItem = job.items.find((it) => it.status === 'pending');
      if (pendingItem) {
        return { job, item: pendingItem };
      }
    }
    return null;
  }

  private recalculateJobStatus(job: CrawlJob): void {
    if (job.items.length === 0) return;

    const hasPendingOrCrawling = job.items.some(
      (it) => it.status === 'pending' || it.status === 'crawling'
    );

    if (!hasPendingOrCrawling) {
      const anyCompleted = job.items.some((it) => it.status === 'completed');
      job.status = anyCompleted ? 'completed' : 'failed';
    } else {
      const anyCrawlingOrDone = job.items.some(
        (it) => it.status === 'crawling' || it.status === 'completed' || it.status === 'failed'
      );
      if (anyCrawlingOrDone) {
        job.status = 'crawling';
      }
    }
  }
}
