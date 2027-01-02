/**
 * Which bank or mobile money network an account is with. The list is the family's, plus any added in this
 * book. "Another one" asks for a name; it is added to the list when the account is saved.
 */
import { View } from "react-native";
import { Chips, Meta, TextField } from "./ui";
import { NEW_PROVIDER, providerOptions, type Provider, type ProviderList } from "@/lib/charges";
import { useApi } from "@/lib/useApi";

/** The chosen one: an id from the list (or the "another one" marker) and the name to keep with the account. */
export type ProviderChoice = { id: string; name: string };
export const NO_PROVIDER: ProviderChoice = { id: "", name: "" };

/** The list for a book (or the family's own, with no book yet). Loaded only while `wanted`. */
export function useProviders(entityId: string | null, wanted: boolean) {
  const load = useApi<ProviderList>(wanted ? `/finance/charges/providers/${entityId ? `?entity_id=${encodeURIComponent(entityId)}` : ""}` : null);
  return { list: load.data, providers: Array.isArray(load.data?.providers) ? (load.data?.providers as Provider[]) : [], reload: load.reload };
}

export function ProviderPick({ kind, providers, value, onChange, allowNew = true }: {
  kind: "bank" | "mobile"; providers: Provider[]; value: ProviderChoice; onChange: (c: ProviderChoice) => void; allowNew?: boolean;
}) {
  const label = kind === "bank" ? "Which bank" : "Which network";
  const options = providerOptions(providers, kind).filter((o) => allowNew || o.id !== NEW_PROVIDER);
  // Nothing to choose from and nothing to add: the question isn't asked.
  if (!options.length) return null;
  return (
    <View style={{ marginBottom: 12 }}>
      <Meta style={{ marginBottom: 2 }}>{label}</Meta>
      <Chips label={label} value={value.id} options={options}
        onChange={(id) => onChange({ id, name: id === NEW_PROVIDER ? (value.id === NEW_PROVIDER ? value.name : "") : providers.find((p) => p.id === id)?.name || "" })} />
      {value.id === NEW_PROVIDER ? (
        <TextField label={kind === "bank" ? "Name of the bank" : "Name of the network"} value={value.name} onChangeText={(name) => onChange({ id: NEW_PROVIDER, name })} />
      ) : null}
    </View>
  );
}
