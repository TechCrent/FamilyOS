import { Linking, Text, View } from "react-native";
import { AppWindow, Building2, Star } from "lucide-react-native";
import { Appear } from "@/design/Motion";
import { useDetailParams } from "@/design/Split";
import { useTheme } from "@/design/theme";
import { FONT } from "@/design/fonts";
import { Body, Empty, ErrorNote, Facts, Meta, Row, Rows, Screen, SecondaryButton, SectionHead, Skeleton, StatusDot, Title } from "@/design/ui";
import { labelFor, statusTone } from "@/lib/format";
import { ratingWords, shownReviews, type Listing, type Review } from "@/lib/services";
import { useApi } from "@/lib/useApi";

/** One app or provider: what it is, what the family may do with it, and what people think. */
export default function ListingScreen() {
  const { id, kind } = useDetailParams<{ id: string; kind: string }>();
  const provider = kind === "provider";
  const base = `/directory/${provider ? "providers" : "applications"}/${id}`;
  const item = useApi<Listing>(`${base}/`);
  const reviews = useApi<Review[]>(`${base}/reviews/`);
  const { colors } = useTheme();
  const l = item.data;
  if (!l) return <Screen back title={provider ? "Provider" : "App"}>{item.error ? <ErrorNote message={item.error} onRetry={item.refresh} /> : <Skeleton rows={4} />}</Screen>;
  const Icon = provider ? Building2 : AppWindow;
  const read = shownReviews(reviews.data || []);
  return (
    <Screen name={l.name} back onRefresh={item.refresh} refreshing={item.refreshing}>
      <Appear>
        <View style={{ flexDirection: "row", gap: 14, alignItems: "center" }}>
          <View style={{ width: 56, height: 56, borderRadius: 16, backgroundColor: colors["surface-2"], alignItems: "center", justifyContent: "center" }}>
            <Icon size={26} color={colors.text} strokeWidth={1.5} />
          </View>
          <View style={{ flex: 1, gap: 4 }}>
            <Title size={25}>{l.name}</Title>
            <StatusDot label={labelFor(l.status)} tone={statusTone(l.status)} />
          </View>
        </View>
      </Appear>
      {l.description ? <Text style={{ color: colors["text-secondary"], fontFamily: FONT.body, fontSize: 16, lineHeight: 25, marginTop: 14 }}>{l.description}</Text> : null}
      {l.restrictions ? <View style={{ marginTop: 12 }}><Body tone="secondary">Restrictions: {l.restrictions}</Body></View> : null}
      {l.website ? <View style={{ marginTop: 14 }}><SecondaryButton label="Open the website" onPress={() => void Linking.openURL(l.website)} /></View> : null}
      <View style={{ marginTop: 14 }}>
        <Facts items={[
          ["Kind", l.category?.name], ["For", l.scope === "personal" ? "Just one person" : "The family"], ["Listed by", l.catalogue_owner_name || l.catalogue_owner],
          ["Provider", provider && l.provider_type ? labelFor(l.provider_type) : null], ["Checked", provider && l.verification ? labelFor(l.verification) : null],
          ["On", l.platforms?.length ? l.platforms.join(", ") : null],
        ]} />
      </View>
      {provider && (l.services || []).length ? (
        <>
          <SectionHead title="What they do" aside={(l.services || []).length} />
          <Rows>{(l.services || []).map((s) => <Row key={s.id} title={s.name} meta={[s.areas_served, s.pricing].filter(Boolean).join(" · ") || null} arrow={false} />)}</Rows>
        </>
      ) : null}
      <SectionHead title="What people think" aside={read.length || undefined} />
      {read.length ? (
        <Rows>
          {read.map((r) => (
            <Row key={r.id} icon={Star} title={r.author} arrow={false}
              meta={[ratingWords(r.rating), r.body, r.advantages && `Good: ${r.advantages}`, r.disadvantages && `Not so good: ${r.disadvantages}`].filter(Boolean).join(" · ")} />
          ))}
        </Rows>
      ) : <Empty icon={Star}>No reviews yet.</Empty>}
      <Meta style={{ marginTop: 10 }}>A review is one person's view.</Meta>
    </Screen>
  );
}
