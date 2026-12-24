/**
 * Answers that come from a known list, so they are chosen and never typed.
 * apps/console/src/lib/choices.ts and apps/family/lib/choices.ts are the same file. Keep the two identical.
 */

export type Choice = { value: string; label: string };

const same = (values: string[]): Choice[] => values.map((value) => ({ value, label: value }));

/** The choices, with what is already saved added when it isn't one of them, so an old answer is never lost. */
export function withCurrent(choices: Choice[], current: string | null | undefined): Choice[] {
  if (!current || choices.some((c) => c.value === current)) return choices;
  return [{ value: current, label: current }, ...choices];
}

export const GENDERS: Choice[] = [{ value: "male", label: "Male" }, { value: "female", label: "Female" }];

/** What someone's emergency contact is to them. */
export const RELATIONS: Choice[] = same([
  "Husband", "Wife", "Partner", "Father", "Mother", "Son", "Daughter", "Brother", "Sister", "Grandfather",
  "Grandmother", "Grandson", "Granddaughter", "Uncle", "Aunt", "Nephew", "Niece", "Cousin", "Father-in-law",
  "Mother-in-law", "Brother-in-law", "Sister-in-law", "Guardian", "Friend", "Neighbour", "Colleague", "Doctor",
  "Religious leader", "Other",
]);

/** What a meter is read in. */
export const METER_UNITS: Choice[] = same(["kWh", "m³", "litres", "gallons", "cylinders", "GB", "units"]);

// Where the family lives, set when the app is built (docs/setup/region.md). Offered first, and filled in for them.
export const HOME_COUNTRY = process.env.NEXT_PUBLIC_HOME_COUNTRY || process.env.EXPO_PUBLIC_HOME_COUNTRY || "";
export const HOME_CURRENCY = (process.env.NEXT_PUBLIC_HOME_CURRENCY || process.env.EXPO_PUBLIC_HOME_CURRENCY || "USD").toUpperCase();

const homeFirst = (choices: Choice[], home: string): Choice[] =>
  [...choices.filter((c) => c.value === home), ...choices.filter((c) => c.value !== home)];

const COUNTRY_NAMES = [
  "Afghanistan", "Albania", "Algeria", "Andorra", "Angola", "Antigua and Barbuda", "Argentina", "Armenia", "Australia",
  "Austria", "Azerbaijan", "Bahamas", "Bahrain", "Bangladesh", "Barbados", "Belarus", "Belgium", "Belize", "Benin",
  "Bhutan", "Bolivia", "Bosnia and Herzegovina", "Botswana", "Brazil", "Brunei", "Bulgaria", "Burkina Faso", "Burundi",
  "Cabo Verde", "Cambodia", "Cameroon", "Canada", "Central African Republic", "Chad", "Chile", "China", "Colombia",
  "Comoros", "Congo", "Costa Rica", "Côte d'Ivoire", "Croatia", "Cuba", "Cyprus", "Czechia",
  "Democratic Republic of the Congo", "Denmark", "Djibouti", "Dominica", "Dominican Republic", "Ecuador", "Egypt",
  "El Salvador", "Equatorial Guinea", "Eritrea", "Estonia", "Eswatini", "Ethiopia", "Fiji", "Finland", "France",
  "Gabon", "Gambia", "Georgia", "Germany", "Ghana", "Greece", "Grenada", "Guatemala", "Guinea", "Guinea-Bissau",
  "Guyana", "Haiti", "Honduras", "Hong Kong", "Hungary", "Iceland", "India", "Indonesia", "Iran", "Iraq", "Ireland",
  "Israel", "Italy", "Jamaica", "Japan", "Jordan", "Kazakhstan", "Kenya", "Kiribati", "Kosovo", "Kuwait", "Kyrgyzstan",
  "Laos", "Latvia", "Lebanon", "Lesotho", "Liberia", "Libya", "Liechtenstein", "Lithuania", "Luxembourg", "Madagascar",
  "Malawi", "Malaysia", "Maldives", "Mali", "Malta", "Marshall Islands", "Mauritania", "Mauritius", "Mexico",
  "Micronesia", "Moldova", "Monaco", "Mongolia", "Montenegro", "Morocco", "Mozambique", "Myanmar", "Namibia", "Nauru",
  "Nepal", "Netherlands", "New Zealand", "Nicaragua", "Niger", "Nigeria", "North Korea", "North Macedonia", "Norway",
  "Oman", "Pakistan", "Palau", "Palestine", "Panama", "Papua New Guinea", "Paraguay", "Peru", "Philippines", "Poland",
  "Portugal", "Qatar", "Romania", "Russia", "Rwanda", "Saint Kitts and Nevis", "Saint Lucia",
  "Saint Vincent and the Grenadines", "Samoa", "San Marino", "Sao Tome and Principe", "Saudi Arabia", "Senegal",
  "Serbia", "Seychelles", "Sierra Leone", "Singapore", "Slovakia", "Slovenia", "Solomon Islands", "Somalia",
  "South Africa", "South Korea", "South Sudan", "Spain", "Sri Lanka", "Sudan", "Suriname", "Sweden", "Switzerland",
  "Syria", "Taiwan", "Tajikistan", "Tanzania", "Thailand", "Timor-Leste", "Togo", "Tonga", "Trinidad and Tobago",
  "Tunisia", "Turkey", "Turkmenistan", "Tuvalu", "Uganda", "Ukraine", "United Arab Emirates", "United Kingdom",
  "United States", "Uruguay", "Uzbekistan", "Vanuatu", "Vatican City", "Venezuela", "Vietnam", "Yemen", "Zambia",
  "Zimbabwe",
];
export const COUNTRIES: Choice[] = homeFirst(same(COUNTRY_NAMES), HOME_COUNTRY);

const CURRENCY_NAMES = [
  "AED UAE dirham", "AFN Afghan afghani", "ALL Albanian lek", "AMD Armenian dram", "AOA Angolan kwanza",
  "ARS Argentine peso", "AUD Australian dollar", "AZN Azerbaijani manat", "BAM Bosnian mark", "BBD Barbados dollar",
  "BDT Bangladeshi taka", "BGN Bulgarian lev", "BHD Bahraini dinar", "BIF Burundian franc", "BMD Bermudian dollar",
  "BND Brunei dollar", "BOB Bolivian boliviano", "BRL Brazilian real", "BSD Bahamian dollar", "BTN Bhutanese ngultrum",
  "BWP Botswana pula", "BYN Belarusian ruble", "BZD Belize dollar", "CAD Canadian dollar", "CDF Congolese franc",
  "CHF Swiss franc", "CLP Chilean peso", "CNY Chinese yuan", "COP Colombian peso", "CRC Costa Rican colon",
  "CUP Cuban peso", "CVE Cape Verdean escudo", "CZK Czech koruna", "DJF Djiboutian franc", "DKK Danish krone",
  "DOP Dominican peso", "DZD Algerian dinar", "EGP Egyptian pound", "ERN Eritrean nakfa", "ETB Ethiopian birr",
  "EUR Euro", "FJD Fijian dollar", "GBP British pound", "GEL Georgian lari", "GHS Ghana cedi", "GMD Gambian dalasi",
  "GNF Guinean franc", "GTQ Guatemalan quetzal", "GYD Guyanese dollar", "HKD Hong Kong dollar", "HNL Honduran lempira",
  "HTG Haitian gourde", "HUF Hungarian forint", "IDR Indonesian rupiah", "ILS Israeli shekel", "INR Indian rupee",
  "IQD Iraqi dinar", "IRR Iranian rial", "ISK Icelandic krona", "JMD Jamaican dollar", "JOD Jordanian dinar",
  "JPY Japanese yen", "KES Kenyan shilling", "KGS Kyrgyz som", "KHR Cambodian riel", "KMF Comorian franc",
  "KRW South Korean won", "KWD Kuwaiti dinar", "KZT Kazakhstani tenge", "LAK Lao kip", "LBP Lebanese pound",
  "LKR Sri Lankan rupee", "LRD Liberian dollar", "LSL Lesotho loti", "LYD Libyan dinar", "MAD Moroccan dirham",
  "MDL Moldovan leu", "MGA Malagasy ariary", "MKD Macedonian denar", "MMK Myanmar kyat", "MNT Mongolian tugrik",
  "MRU Mauritanian ouguiya", "MUR Mauritian rupee", "MVR Maldivian rufiyaa", "MWK Malawian kwacha", "MXN Mexican peso",
  "MYR Malaysian ringgit", "MZN Mozambican metical", "NAD Namibian dollar", "NGN Nigerian naira",
  "NIO Nicaraguan cordoba", "NOK Norwegian krone", "NPR Nepalese rupee", "NZD New Zealand dollar", "OMR Omani rial",
  "PAB Panamanian balboa", "PEN Peruvian sol", "PGK Papua New Guinean kina", "PHP Philippine peso",
  "PKR Pakistani rupee", "PLN Polish zloty", "PYG Paraguayan guarani", "QAR Qatari riyal", "RON Romanian leu",
  "RSD Serbian dinar", "RUB Russian ruble", "RWF Rwandan franc", "SAR Saudi riyal", "SCR Seychellois rupee",
  "SDG Sudanese pound", "SEK Swedish krona", "SGD Singapore dollar", "SLE Sierra Leonean leone", "SOS Somali shilling",
  "SRD Surinamese dollar", "SSP South Sudanese pound", "STN Sao Tome dobra", "SYP Syrian pound",
  "SZL Eswatini lilangeni", "THB Thai baht", "TJS Tajikistani somoni", "TMT Turkmenistani manat", "TND Tunisian dinar",
  "TOP Tongan paanga", "TRY Turkish lira", "TTD Trinidad and Tobago dollar", "TWD Taiwan dollar",
  "TZS Tanzanian shilling", "UAH Ukrainian hryvnia", "UGX Ugandan shilling", "USD US dollar", "UYU Uruguayan peso",
  "UZS Uzbekistani som", "VES Venezuelan bolivar", "VND Vietnamese dong", "VUV Vanuatu vatu", "WST Samoan tala",
  "XAF Central African CFA franc", "XCD East Caribbean dollar", "XOF West African CFA franc", "XPF CFP franc",
  "YER Yemeni rial", "ZAR South African rand", "ZMW Zambian kwacha", "ZWG Zimbabwe gold",
];
export const CURRENCIES: Choice[] = homeFirst(
  CURRENCY_NAMES.map((c) => ({ value: c.slice(0, 3), label: `${c.slice(0, 3)} · ${c.slice(4)}` })), HOME_CURRENCY);
