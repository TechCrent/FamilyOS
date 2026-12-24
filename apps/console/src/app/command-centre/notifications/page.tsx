"use client";

import { DeliveryHistory } from "@/components/DeliveryHistory";
import { MutedList } from "@/components/MutedList";
import { NotificationsInbox } from "@/components/NotificationsInbox";

/** Family mode: every notice, from the family app and Family Circle, with an App filter. */
export default function NotificationsPage() {
  return (
    <>
      <NotificationsInbox />
      <div style={{ marginTop: 32 }}>
        <MutedList />
      </div>
      <section style={{ marginTop: 32 }}>
        <DeliveryHistory />
      </section>
    </>
  );
}
