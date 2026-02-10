import { List, Icon, ActionPanel, Action } from "@raycast/api";
import { useState } from "react";
import { loadPredictions, findContact, formatTimeAgo } from "./lib/predictions";

export default function PredictNextMessage() {
  const [search, setSearch] = useState("");
  const predictions = loadPredictions();
  const filtered = search ? findContact(predictions, search) : predictions.slice(0, 20);

  return (
    <List searchBarPlaceholder="Search contacts..." onSearchTextChange={setSearch}>
      {filtered.map((p) => {
        const hasCandidates = p.candidate_messages.length > 0;

        if (!hasCandidates) {
          return (
            <List.Item
              key={p.counterparty_id}
              icon={Icon.Person}
              title={p.display_name || p.counterparty_id}
              subtitle="Generation not enabled"
              accessories={[{ text: formatTimeAgo(p.last_contact_ts) }]}
            />
          );
        }

        return (
          <List.Section key={p.counterparty_id} title={p.display_name || p.counterparty_id}>
            {p.candidate_messages.map((msg, i) => (
              <List.Item
                key={`${p.counterparty_id}-${i}`}
                icon={Icon.Message}
                title={msg}
                accessories={[{ text: `#${i + 1}` }]}
                actions={
                  <ActionPanel>
                    <Action.CopyToClipboard title="Copy Message" content={msg} />
                  </ActionPanel>
                }
              />
            ))}
          </List.Section>
        );
      })}
    </List>
  );
}
