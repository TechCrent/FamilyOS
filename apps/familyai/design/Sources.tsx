import { useState } from "react";
import { View } from "react-native";
import { Bell, FileText, Globe, MessageSquare, Phone } from "lucide-react-native";
import { PART_LABEL, type AnswerSource, type AssistantMessage } from "@/lib/assistant";
import { plainOf } from "@/lib/answerFormat";
import { placeOf } from "@/lib/texts";
import { LinkButton, Meta, Row, Rows, SectionHead, Sheet } from "./ui";

/** What an answer is based on, one tap away so the answer itself reads like Gemini's: what each
 * part came from, then the records, texts, calls and notifications used, and where it looked. */
export function Sources({ m, open, onClose, onRecord, onText, onPage }: { m: AssistantMessage; open: boolean; onClose: () => void; onRecord: (s: AnswerSource) => void; onText: (s: AnswerSource) => void; onPage: (s: AnswerSource) => void }) {
  const [all, setAll] = useState(false);
  const of = (type: string) => m.sources.filter((s) => s.type === type);
  const records = m.sources.filter((s) => !s.type.startsWith("Phone") && s.type !== "WebPage");
  const pages = of("WebPage");
  const fromPhone = [["Texts", MessageSquare, of("PhoneText")], ["Calls", Phone, of("PhoneCall")], ["Notifications", Bell, of("PhoneNotification")]] as const;
  const most = (list: AnswerSource[]) => (all ? list : list.slice(0, 5));
  const more = fromPhone.some(([, , list]) => list.length > 5);
  return (
    <Sheet open={open} title="Sources" onClose={onClose}>
      <View style={{ paddingBottom: 8 }}>
        {m.parts.length > 1 ? m.parts.map((p, i) => {
          const words = plainOf(p.text).replace(/\s+/g, " ");
          return <Meta key={i} style={{ marginBottom: 6 }}>{`${PART_LABEL[p.kind]}: \u201c${words.slice(0, 70)}${words.length > 70 ? "\u2026" : ""}\u201d`}</Meta>;
        }) : null}
        {records.length ? (
          <>
            <SectionHead title="Your records" />
            <Rows>
              {records.map((s) => (
                <Row key={s.ref} icon={FileText} title={s.title} strong={false} muted={!s.available} aside={s.available ? null : "No access"}
                  onPress={s.available && s.id ? () => onRecord(s) : undefined} />
              ))}
            </Rows>
          </>
        ) : null}
        {pages.length ? (
          <>
            <SectionHead title="Web pages" />
            <Rows>
              {pages.map((s) => <Row key={s.ref} icon={Globe} title={s.title} strong={false} aside={s.site} onPress={s.url ? () => onPage(s) : undefined} />)}
            </Rows>
          </>
        ) : null}
        {fromPhone.map(([title, icon, list]) => list.length ? (
          <View key={title}>
            <SectionHead title={m.phone ? `${title} on ${m.phone}` : title} aside={list.length} />
            <Rows>{most(list).map((s) => <Row key={s.ref} icon={icon} title={s.title} strong={false}
              onPress={s.type === "PhoneText" && placeOf(s) ? () => onText(s) : undefined} />)}</Rows>
          </View>
        ) : null)}
        {more && !all ? <LinkButton label="Show all" onPress={() => setAll(true)} /> : null}
        {m.checked?.length ? <Meta style={{ marginTop: 14 }}>{`Checked: ${m.checked.join(", ")}`}</Meta> : null}
      </View>
    </Sheet>
  );
}
