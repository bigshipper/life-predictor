/** TypeScript interfaces matching predictions.json schema */

export interface Prediction {
  counterparty_id: string;
  display_name: string | null;
  p_within_1h: number;
  p_within_6h: number;
  p_within_24h: number;
  likely_within_seconds: number;
  likely_within: string;
  likely_windows: string[];
  current_bin: number;
  last_contact_ts: number | null;
  direction_of_last: string | null;
  candidate_messages: string[];
  updated_at: number | null;
}

export interface PredictionsFile {
  generated_at: number;
  version: string;
  predictions: Prediction[];
}

export const BIN_LABELS = ["<5m", "5-30m", "30m-2h", "2-6h", "6-24h", "1-7d", ">7d"];
