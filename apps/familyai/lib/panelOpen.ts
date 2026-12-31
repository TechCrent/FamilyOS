/**
 * What the panel does when it's opened. A web page or another app can open familyai://assist too, so only a link
 * FamilyAI made itself (`mine`, checked by PanelKey.kt) shows the chat's answer or starts listening; any other waits
 * for a tap.
 */
export function panelOpen(link: { t?: string; show?: string }, mine: boolean): "answer" | "listen" | "wait" {
  if (!mine) return "wait";
  return link.show && link.show === link.t ? "answer" : "listen";
}
