import { build } from "vite";
import fs from "node:fs";
import path from "node:path";

const rootDir = process.cwd();
const distChrome = path.join(rootDir, "dist/chrome");
const distSafari = path.join(rootDir, "dist/safari");

async function buildExtension() {
  console.log("Building Browser Shield Chrome & Safari extension bundles...");

  // 1. Build Content Script
  await build({
    configFile: false,
    build: {
      outDir: path.join(distChrome),
      emptyOutDir: true,
      lib: {
        entry: path.join(rootDir, "extensions/chrome/content-script.ts"),
        name: "ContentScript",
        formats: ["iife"],
        fileName: () => "content-script.js"
      }
    }
  });

  // 2. Build Background Service Worker
  await build({
    configFile: false,
    build: {
      outDir: path.join(distChrome),
      emptyOutDir: false,
      lib: {
        entry: path.join(rootDir, "extensions/chrome/background.ts"),
        name: "BackgroundWorker",
        formats: ["iife"],
        fileName: () => "background.js"
      }
    }
  });

  // 3. Build Popup UI & Options Page
  await build({
    configFile: false,
    build: {
      outDir: path.join(distChrome),
      emptyOutDir: false,
      rollupOptions: {
        input: {
          popup: path.join(rootDir, "packages/ui/popup.html"),
          options: path.join(rootDir, "packages/ui/options.html")
        },
        output: {
          entryFileNames: "[name].js",
          chunkFileNames: "[name].js",
          assetFileNames: "[name].[ext]"
        }
      }
    }
  });

  // 4. Flatten HTML files to dist/chrome root if nested
  const nestedPopup = path.join(distChrome, "packages/ui/popup.html");
  const nestedOptions = path.join(distChrome, "packages/ui/options.html");
  if (fs.existsSync(nestedPopup)) {
    fs.copyFileSync(nestedPopup, path.join(distChrome, "popup.html"));
    fs.copyFileSync(nestedOptions, path.join(distChrome, "options.html"));
    fs.rmSync(path.join(distChrome, "packages"), { recursive: true, force: true });
  }

  // 5. Copy Manifest & HTML/CSS to dist/chrome
  fs.copyFileSync(
    path.join(rootDir, "extensions/chrome/manifest.json"),
    path.join(distChrome, "manifest.json")
  );

  // 6. Duplicate build artifacts to dist/safari
  if (fs.existsSync(distSafari)) {
    fs.rmSync(distSafari, { recursive: true, force: true });
  }
  fs.cpSync(distChrome, distSafari, { recursive: true });
  fs.copyFileSync(
    path.join(rootDir, "extensions/safari/manifest.json"),
    path.join(distSafari, "manifest.json")
  );

  console.log("✅ Extension bundles compiled successfully to dist/chrome and dist/safari!");
}

buildExtension().catch((err) => {
  console.error("Build failed:", err);
  process.exit(1);
});
