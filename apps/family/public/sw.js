// Shows a notice when one arrives. It carries nothing, so the words are always the same. This keeps no pages and no data.
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) => event.waitUntil(self.clients.claim()));

self.addEventListener("push", (event) => {
  event.waitUntil((async () => {
    const pages = await self.clients.matchAll({ type: "window" });
    pages.forEach((page) => page.postMessage("notice"));
    await self.registration.showNotification("FamilyOS", { body: "You have a new notice", icon: "/icon-192.png", tag: "notice", renotify: true });
  })());
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  event.waitUntil((async () => {
    const [page] = await self.clients.matchAll({ type: "window" });
    if (!page) return self.clients.openWindow("/notifications");
    await page.focus();
    return page.navigate("/notifications");
  })());
});
