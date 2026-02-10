import { readFileSync, existsSync } from "fs";
import { homedir } from "os";
import { join } from "path";
import type { Prediction, PredictionsFile } from "./types";

const PREDICTIONS_PATH = join(homedir(), ".life-predictor", "predictions.json");

export function loadPredictions(): Prediction[] {
  if (!existsSync(PREDICTIONS_PATH)) {
    return [];
  }
  const raw = readFileSync(PREDICTIONS_PATH, "utf-8");
  const data: PredictionsFile = JSON.parse(raw);
  return data.predictions || [];
}

export function getTopByProbability(
  predictions: Prediction[],
  key: "p_within_1h" | "p_within_6h" | "p_within_24h" = "p_within_6h",
  limit = 20,
): Prediction[] {
  return [...predictions].sort((a, b) => b[key] - a[key]).slice(0, limit);
}

export function findContact(predictions: Prediction[], query: string): Prediction[] {
  const q = query.toLowerCase();
  return predictions.filter(
    (p) =>
      p.counterparty_id.toLowerCase().includes(q) ||
      (p.display_name && p.display_name.toLowerCase().includes(q)),
  );
}

export function formatTimeAgo(ts: number | null): string {
  if (!ts) return "—";
  const ago = Date.now() / 1000 - ts;
  if (ago < 60) return "just now";
  if (ago < 3600) return `${Math.floor(ago / 60)}m ago`;
  if (ago < 86400) return `${Math.floor(ago / 3600)}h ago`;
  return `${Math.floor(ago / 86400)}d ago`;
}

export function formatPercent(p: number): string {
  return `${Math.round(p * 100)}%`;
}
