import { bootstrapEngine } from "../../packages/core/src/engine.js";

// Execute Browser Shield behavior engine on page load
bootstrapEngine().catch((err) => {
  console.error("[Browser Shield] Failed to bootstrap core engine:", err);
});
