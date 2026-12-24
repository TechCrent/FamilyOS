/** D04 contacts: shapes and the phone actions a channel offers. The server filters every field. */

export type Channel = { id: string; channel_type: string; value: string; label: string; is_sensitive: boolean; verification_status: string; status: string };
export type Address = { id: string; category: string; line1: string; area: string; city: string; region: string; country: string };

export type Contact = {
  id: string;
  ownership_type: string;
  display_name: string;
  identity_type: string;
  organisation_name: string;
  title: string;
  occupation: string;
  categories: string[];
  is_emergency: boolean;
  emergency_kind: string;
  status: string;
  owner: string | null;
  is_owner: boolean;
  can_edit: boolean;
  channels: Channel[];
  addresses: Address[];
  hidden_sensitive: boolean;
  shared_notes?: string;
  instructions?: string;
  availability?: string;
  private_notes?: string;
};

export type ContactsOverview = {
  can: { manage: boolean };
  businesses: { id: string; name: string }[];
  categories: string[];
};

export const PHONE_TYPES = ["mobile", "personal_mobile", "landline", "whatsapp", "phone", "work_phone", "home_phone"];

export type ChannelAction = { label: string; url: string };

/** What the phone can do with a channel: call, text, WhatsApp or email. */
export function actionsForChannel(c: Pick<Channel, "channel_type" | "value">): ChannelAction[] {
  const value = c.value.trim();
  if (!value) return [];
  const digits = value.replace(/[^\d+]/g, "");
  if (c.channel_type === "email") return [{ label: "Email", url: `mailto:${value}` }];
  if (c.channel_type === "whatsapp") return [{ label: "WhatsApp", url: `https://wa.me/${digits.replace(/^\+/, "")}` }];
  if (PHONE_TYPES.includes(c.channel_type) || /phone|mobile|landline/.test(c.channel_type)) {
    const out: ChannelAction[] = [{ label: "Call", url: `tel:${digits}` }];
    if (c.channel_type !== "landline") out.push({ label: "Text", url: `sms:${digits}` });
    return out;
  }
  if (/^https?:\/\//.test(value)) return [{ label: "Open", url: value }];
  return [];
}

/** The main way to reach someone, for the list. */
export function primaryChannel(c: Contact) {
  return c.channels.find((x) => PHONE_TYPES.includes(x.channel_type)) || c.channels.find((x) => x.channel_type === "email") || c.channels[0] || null;
}
