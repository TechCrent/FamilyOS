/** The three-letter currency codes the apps offer (ISO 4217), as in the family app's lib/choices.ts. */
export const CURRENCY_CODES = `
  AED AFN ALL AMD AOA ARS AUD AZN BAM BBD BDT BGN BHD BIF BMD BND BOB BRL
  BSD BTN BWP BYN BZD CAD CDF CHF CLP CNY COP CRC CUP CVE CZK DJF DKK DOP
  DZD EGP ERN ETB EUR FJD GBP GEL GHS GMD GNF GTQ GYD HKD HNL HTG HUF IDR
  ILS INR IQD IRR ISK JMD JOD JPY KES KGS KHR KMF KRW KWD KZT LAK LBP LKR
  LRD LSL LYD MAD MDL MGA MKD MMK MNT MRU MUR MVR MWK MXN MYR MZN NAD NGN
  NIO NOK NPR NZD OMR PAB PEN PGK PHP PKR PLN PYG QAR RON RSD RUB RWF SAR
  SCR SDG SEK SGD SLE SOS SRD SSP STN SYP SZL THB TJS TMT TND TOP TRY TTD
  TWD TZS UAH UGX USD UYU UZS VES VND VUV WST XAF XCD XOF XPF YER ZAR ZMW
  ZWG
`.trim().split(/\s+/);

/** How a currency is said aloud: one, many, and its small unit. Add yours here; others are read by their code. */
export const SPOKEN: Record<string, { signs: string[]; one: string; many: string; cents?: [string, string] }> = {
  GHS: { signs: ["GH₵", "GHC", "₵"], one: "cedi", many: "cedis", cents: ["pesewa", "pesewas"] },
  NGN: { signs: ["₦"], one: "naira", many: "naira", cents: ["kobo", "kobo"] },
  KES: { signs: ["KSh"], one: "shilling", many: "shillings", cents: ["cent", "cents"] },
  UGX: { signs: ["USh"], one: "shilling", many: "shillings" },
  TZS: { signs: ["TSh"], one: "shilling", many: "shillings" },
  ZAR: { signs: [], one: "rand", many: "rand", cents: ["cent", "cents"] },
  INR: { signs: ["₹"], one: "rupee", many: "rupees", cents: ["paisa", "paise"] },
  XOF: { signs: ["CFA"], one: "franc", many: "francs" },
  XAF: { signs: [], one: "franc", many: "francs" },
  USD: { signs: ["$"], one: "dollar", many: "dollars", cents: ["cent", "cents"] },
  GBP: { signs: ["£"], one: "pound", many: "pounds", cents: ["penny", "pence"] },
  EUR: { signs: ["€"], one: "euro", many: "euros", cents: ["cent", "cents"] },
};
