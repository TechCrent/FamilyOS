const FUND_SOURCES = new Set(["FinancialEntity", "FinancialAccessGrant", "PaymentRequest", "ContributionDue", "DuePaymentNotice", "Loan", "RepaymentReport", "ExpenseClaim"]);

export type Notice = { source_object_type?: string | null; source_object_id?: string | null; restricted?: boolean };

/** Where a notification's record lives in Family Circle. */
export function placeOfNotice({ source_object_type: type, source_object_id: id, restricted }: Notice, messagesOn = false): string | null {
  if (restricted) return null;
  if (type === "Business" && id) return `/business/${id}`;
  if (type === "Conversation" && id) return `/chat/${id}`;
  // While messages are off the tab is hidden: the notice stays here.
  if (type === "CircleProfile") return messagesOn ? "/messages" : null;
  if (type === "AuthSession" || type === "RegisteredDevice" || type === "UserAccount") return "/security";
  if (type === "AppUpdate") return "/update?check=1";
  // A fund's own notice opens the fund; dues and payments, which name no fund, open Shared.
  if (type === "FinancialEntity" && id) return `/fund/${id}`;
  if (type && FUND_SOURCES.has(type)) return "/shared";
  return null;
}
