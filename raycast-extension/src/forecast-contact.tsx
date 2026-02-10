import { List, Detail, Icon, ActionPanel, Action } from "@raycast/api";
import { useState } from "react";
import { loadPredictions, findContact, formatTimeAgo, formatPercent } from "./lib/predictions";
import { BIN_LABELS, Prediction } from "./lib/types";

function ContactDetail({ prediction: p }: { prediction: Prediction }) {
  const markdown = `
# ${p.display_name || p.counterparty_id}

## Reply Probabilities
| Timeframe | Probability |
|-----------|------------|
| Within 1 hour | ${formatPercent(p.p_within_1h)} |
| Within 6 hours | ${formatPercent(p.p_within_6h)} |
| Within 24 hours | ${formatPercent(p.p_within_24h)} |

## Timing
- **80% likely within**: ${p.likely_within || "Unknown"}
- **Most likely window**: ${p.likely_windows.join(", ") || "Unknown"}
- **Last contact**: ${formatTimeAgo(p.last_contact_ts)}
- **Last direction**: ${p.direction_of_last === "inbound" ? "They messaged you" : "You messaged them"}

## Best Follow-up Time
${p.p_within_1h > 0.5 ? "They're likely to respond soon — a message now would be well-timed." : p.p_within_6h > 0.5 ? "Good chance of a response within the next few hours." : "Response may take a while. Consider timing your message for their active window."}
`;

  return (
    <Detail
      markdown={markdown}
      metadata={
        <Detail.Metadata>
          <Detail.Metadata.Label title="Contact" text={p.counterparty_id} />
          <Detail.Metadata.Label title="80% Likely Within" text={p.likely_within || "—"} />
          <Detail.Metadata.Label title="1h" text={formatPercent(p.p_within_1h)} />
          <Detail.Metadata.Label title="6h" text={formatPercent(p.p_within_6h)} />
          <Detail.Metadata.Label title="24h" text={formatPercent(p.p_within_24h)} />
        </Detail.Metadata>
      }
    />
  );
}

export default function ForecastContact() {
  const [search, setSearch] = useState("");
  const predictions = loadPredictions();
  const filtered = search ? findContact(predictions, search) : predictions.slice(0, 20);

  return (
    <List
      searchBarPlaceholder="Search contacts..."
      onSearchTextChange={setSearch}
      isShowingDetail
    >
      {filtered.map((p) => (
        <List.Item
          key={p.counterparty_id}
          icon={Icon.Person}
          title={p.display_name || p.counterparty_id}
          subtitle={formatPercent(p.p_within_6h)}
          detail={<List.Item.Detail markdown={`**ETA**: ${p.likely_within || "—"} | **1h**: ${formatPercent(p.p_within_1h)} | **6h**: ${formatPercent(p.p_within_6h)} | **24h**: ${formatPercent(p.p_within_24h)}\n\nWindows: ${p.likely_windows.join(", ") || "—"}\nLast: ${formatTimeAgo(p.last_contact_ts)}`} />}
          actions={
            <ActionPanel>
              <Action.Push title="Full Forecast" target={<ContactDetail prediction={p} />} />
            </ActionPanel>
          }
        />
      ))}
    </List>
  );
}
