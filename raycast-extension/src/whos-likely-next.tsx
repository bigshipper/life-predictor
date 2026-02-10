import { List, Icon } from "@raycast/api";
import { loadPredictions, getTopByProbability, formatTimeAgo, formatPercent } from "./lib/predictions";
import { BIN_LABELS } from "./lib/types";

export default function WhosLikelyNext() {
  const predictions = loadPredictions();
  const top = getTopByProbability(predictions, "p_within_6h", 20);

  if (top.length === 0) {
    return (
      <List>
        <List.EmptyView
          title="No Predictions Available"
          description="Run 'life-predictor train' to generate predictions."
          icon={Icon.Clock}
        />
      </List>
    );
  }

  return (
    <List searchBarPlaceholder="Filter contacts...">
      {top.map((p, i) => (
        <List.Item
          key={p.counterparty_id}
          icon={Icon.Person}
          title={p.display_name || p.counterparty_id}
          subtitle={p.likely_within ? `ETA: ${p.likely_within}` : `${formatPercent(p.p_within_6h)} within 6h`}
          accessories={[
            { text: `${formatPercent(p.p_within_6h)} in 6h` },
            { text: formatTimeAgo(p.last_contact_ts) },
            { icon: p.direction_of_last === "inbound" ? Icon.ArrowDown : Icon.ArrowUp },
          ]}
        />
      ))}
    </List>
  );
}
