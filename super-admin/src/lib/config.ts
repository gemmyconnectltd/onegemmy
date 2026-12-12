import designTokens from "../design-system/tokens.json";
// Super Admin settings: the platform brand and the currency list/formatting the admin screens use.

export const siteConfig = {
  name: "Pesaa",
  title: "Pesaa Super Admin",
  company: "Pesaa",
  // Where "open the customer app" style links go (the product, a separate deployment).
  appUrl: (process.env.NEXT_PUBLIC_APP_URL || "http://localhost:3000").replace(/\/+$/, ""),
  // The public website (pesaa.io): Website › Preview opens drafts there, and page links point there.
  // Production builds default to pesaa.io; set NEXT_PUBLIC_WEBSITE_URL for staging or another domain.
  websiteUrl: (process.env.NEXT_PUBLIC_WEBSITE_URL || (process.env.NODE_ENV === "production" ? "https://pesaa.io" : "http://localhost:3002")).replace(/\/+$/, ""),
};

export type Theme = "light" | "dark";

export const baseThemeLight = designTokens.light;
export const baseThemeDark = designTokens.dark;
export const BRAND_COLOR = designTokens.primary;

export const currencies = [
  { code: "AFN", symbol: "؋", name: "Afghan Afghani" },
  { code: "ALL", symbol: "L", name: "Albanian Lek" },
  { code: "DZD", symbol: "د.ج", name: "Algerian Dinar" },
  { code: "AOA", symbol: "Kz", name: "Angolan Kwanza" },
  { code: "ARS", symbol: "$", name: "Argentine Peso" },
  { code: "AMD", symbol: "֏", name: "Armenian Dram" },
  { code: "AWG", symbol: "ƒ", name: "Aruban Florin" },
  { code: "AUD", symbol: "$", name: "Australian Dollar" },
  { code: "AZN", symbol: "₼", name: "Azerbaijani Manat" },
  { code: "BSD", symbol: "$", name: "Bahamian Dollar" },
  { code: "BHD", symbol: ".د.ب", name: "Bahraini Dinar" },
  { code: "BDT", symbol: "৳", name: "Bangladeshi Taka" },
  { code: "BBD", symbol: "$", name: "Barbadian Dollar" },
  { code: "BYN", symbol: "Br", name: "Belarusian Ruble" },
  { code: "BZD", symbol: "$", name: "Belize Dollar" },
  { code: "BMD", symbol: "$", name: "Bermudian Dollar" },
  { code: "BTN", symbol: "Nu.", name: "Bhutanese Ngultrum" },
  { code: "BOB", symbol: "Bs.", name: "Bolivian Boliviano" },
  { code: "BAM", symbol: "KM", name: "Bosnia and Herzegovina Convertible Mark" },
  { code: "BWP", symbol: "P", name: "Botswana Pula" },
  { code: "BRL", symbol: "R$", name: "Brazilian Real" },
  { code: "BND", symbol: "$", name: "Brunei Dollar" },
  { code: "BGN", symbol: "лв", name: "Bulgarian Lev" },
  { code: "MMK", symbol: "Ks", name: "Burmese Kyat" },
  { code: "BIF", symbol: "Fr", name: "Burundian Franc" },
  { code: "XPF", symbol: "₣", name: "CFP Franc" },
  { code: "KHR", symbol: "៛", name: "Cambodian Riel" },
  { code: "CAD", symbol: "$", name: "Canadian Dollar" },
  { code: "CVE", symbol: "Esc", name: "Cape Verdean Escudo" },
  { code: "KYD", symbol: "$", name: "Cayman Islands Dollar" },
  { code: "XAF", symbol: "Fr", name: "Central African CFA Franc" },
  { code: "CLP", symbol: "$", name: "Chilean Peso" },
  { code: "CNY", symbol: "¥", name: "Chinese Yuan" },
  { code: "COP", symbol: "$", name: "Colombian Peso" },
  { code: "KMF", symbol: "Fr", name: "Comorian Franc" },
  { code: "CDF", symbol: "FC", name: "Congolese Franc" },
  { code: "CKD", symbol: "$", name: "Cook Islands Dollar" },
  { code: "CRC", symbol: "₡", name: "Costa Rican Colón" },
  { code: "CUC", symbol: "$", name: "Cuban Convertible Peso" },
  { code: "CUP", symbol: "$", name: "Cuban Peso" },
  { code: "CZK", symbol: "Kč", name: "Czech Koruna" },
  { code: "GMD", symbol: "D", name: "Dalasi" },
  { code: "DKK", symbol: "kr", name: "Danish Krone" },
  { code: "MKD", symbol: "den", name: "Denar" },
  { code: "DJF", symbol: "Fr", name: "Djiboutian Franc" },
  { code: "DOP", symbol: "$", name: "Dominican Peso" },
  { code: "XCD", symbol: "$", name: "Eastern Caribbean Dollar" },
  { code: "EGP", symbol: "£", name: "Egyptian Pound" },
  { code: "ERN", symbol: "Nfk", name: "Eritrean Nakfa" },
  { code: "ETB", symbol: "Br", name: "Ethiopian Birr" },
  { code: "EUR", symbol: "€", name: "Euro" },
  { code: "FKP", symbol: "£", name: "Falkland Islands Pound" },
  { code: "FOK", symbol: "kr", name: "Faroese Króna" },
  { code: "FJD", symbol: "$", name: "Fijian Dollar" },
  { code: "GHS", symbol: "₵", name: "Ghanaian Cedi" },
  { code: "GIP", symbol: "£", name: "Gibraltar Pound" },
  { code: "GTQ", symbol: "Q", name: "Guatemalan Quetzal" },
  { code: "GGP", symbol: "£", name: "Guernsey Pound" },
  { code: "GNF", symbol: "Fr", name: "Guinean Franc" },
  { code: "GYD", symbol: "$", name: "Guyanese Dollar" },
  { code: "HTG", symbol: "G", name: "Haitian Gourde" },
  { code: "HNL", symbol: "L", name: "Honduran Lempira" },
  { code: "HKD", symbol: "$", name: "Hong Kong Dollar" },
  { code: "HUF", symbol: "Ft", name: "Hungarian Forint" },
  { code: "ISK", symbol: "kr", name: "Icelandic Króna" },
  { code: "INR", symbol: "₹", name: "Indian Rupee" },
  { code: "IDR", symbol: "Rp", name: "Indonesian Rupiah" },
  { code: "IRR", symbol: "﷼", name: "Iranian Rial" },
  { code: "IQD", symbol: "ع.د", name: "Iraqi Dinar" },
  { code: "ILS", symbol: "₪", name: "Israeli New Shekel" },
  { code: "JMD", symbol: "$", name: "Jamaican Dollar" },
  { code: "JPY", symbol: "¥", name: "Japanese Yen" },
  { code: "JEP", symbol: "£", name: "Jersey Pound" },
  { code: "JOD", symbol: "د.ا", name: "Jordanian Dinar" },
  { code: "KZT", symbol: "₸", name: "Kazakhstani Tenge" },
  { code: "KES", symbol: "KSh", name: "Kenyan Shilling" },
  { code: "KID", symbol: "$", name: "Kiribati Dollar" },
  { code: "KWD", symbol: "د.ك", name: "Kuwaiti Dinar" },
  { code: "KGS", symbol: "с", name: "Kyrgyzstani Som" },
  { code: "LAK", symbol: "₭", name: "Lao Kip" },
  { code: "GEL", symbol: "₾", name: "Lari" },
  { code: "LBP", symbol: "ل.ل", name: "Lebanese Pound" },
  { code: "LSL", symbol: "L", name: "Lesotho Loti" },
  { code: "LRD", symbol: "$", name: "Liberian Dollar" },
  { code: "LYD", symbol: "ل.د", name: "Libyan Dinar" },
  { code: "MOP", symbol: "P", name: "Macanese Pataca" },
  { code: "MGA", symbol: "Ar", name: "Malagasy Ariary" },
  { code: "MWK", symbol: "MK", name: "Malawian Kwacha" },
  { code: "MYR", symbol: "RM", name: "Malaysian Ringgit" },
  { code: "MVR", symbol: ".ރ", name: "Maldivian Rufiyaa" },
  { code: "IMP", symbol: "£", name: "Manx Pound" },
  { code: "MRU", symbol: "UM", name: "Mauritanian Ouguiya" },
  { code: "MUR", symbol: "₨", name: "Mauritian Rupee" },
  { code: "MXN", symbol: "$", name: "Mexican Peso" },
  { code: "MDL", symbol: "L", name: "Moldovan Leu" },
  { code: "MNT", symbol: "₮", name: "Mongolian Tögrög" },
  { code: "MAD", symbol: "DH", name: "Moroccan Dirham" },
  { code: "MZN", symbol: "MT", name: "Mozambican Metical" },
  { code: "NAD", symbol: "$", name: "Namibian Dollar" },
  { code: "NPR", symbol: "₨", name: "Nepalese Rupee" },
  { code: "ANG", symbol: "ƒ", name: "Netherlands Antillean Guilder" },
  { code: "TWD", symbol: "$", name: "New Taiwan Dollar" },
  { code: "NZD", symbol: "$", name: "New Zealand Dollar" },
  { code: "NIO", symbol: "C$", name: "Nicaraguan Córdoba" },
  { code: "NGN", symbol: "₦", name: "Nigerian Naira" },
  { code: "KPW", symbol: "₩", name: "North Korean Won" },
  { code: "NOK", symbol: "kr", name: "Norwegian Krone" },
  { code: "OMR", symbol: "ر.ع.", name: "Omani Rial" },
  { code: "PKR", symbol: "₨", name: "Pakistani Rupee" },
  { code: "PAB", symbol: "B/.", name: "Panamanian Balboa" },
  { code: "PGK", symbol: "K", name: "Papua New Guinean Kina" },
  { code: "PYG", symbol: "₲", name: "Paraguayan Guaraní" },
  { code: "PEN", symbol: "S/.", name: "Peruvian Sol" },
  { code: "PHP", symbol: "₱", name: "Philippine Peso" },
  { code: "PLN", symbol: "zł", name: "Polish Złoty" },
  { code: "GBP", symbol: "£", name: "Pound Sterling" },
  { code: "QAR", symbol: "ر.ق", name: "Qatari Riyal" },
  { code: "RON", symbol: "lei", name: "Romanian Leu" },
  { code: "RUB", symbol: "₽", name: "Russian Ruble" },
  { code: "RWF", symbol: "RWF", name: "Rwandan Franc" },
  { code: "SHP", symbol: "£", name: "Saint Helena Pound" },
  { code: "WST", symbol: "T", name: "Samoan Tālā" },
  { code: "SAR", symbol: "ر.س", name: "Saudi Riyal" },
  { code: "RSD", symbol: "дин.", name: "Serbian Dinar" },
  { code: "SCR", symbol: "₨", name: "Seychellois Rupee" },
  { code: "SLL", symbol: "Le", name: "Sierra Leonean Leone" },
  { code: "SGD", symbol: "$", name: "Singapore Dollar" },
  { code: "SBD", symbol: "$", name: "Solomon Islands Dollar" },
  { code: "SOS", symbol: "Sh", name: "Somali Shilling" },
  { code: "ZAR", symbol: "R", name: "South African Rand" },
  { code: "KRW", symbol: "₩", name: "South Korean Won" },
  { code: "SSP", symbol: "£", name: "South Sudanese Pound" },
  { code: "LKR", symbol: "Rs", name: "Sri Lankan Rupee" },
  { code: "SDG", symbol: "PT", name: "Sudanese Pound" },
  { code: "SRD", symbol: "$", name: "Surinamese Dollar" },
  { code: "SZL", symbol: "L", name: "Swazi Lilangeni" },
  { code: "SEK", symbol: "kr", name: "Swedish Krona" },
  { code: "CHF", symbol: "Fr.", name: "Swiss Franc" },
  { code: "SYP", symbol: "£", name: "Syrian Pound" },
  { code: "STN", symbol: "Db", name: "São Tomé and Príncipe Dobra" },
  { code: "TJS", symbol: "ЅМ", name: "Tajikistani Somoni" },
  { code: "TZS", symbol: "TSh", name: "Tanzanian Shilling" },
  { code: "THB", symbol: "฿", name: "Thai Baht" },
  { code: "TOP", symbol: "T$", name: "Tongan Paʻanga" },
  { code: "TTD", symbol: "$", name: "Trinidad and Tobago Dollar" },
  { code: "TND", symbol: "د.ت", name: "Tunisian Dinar" },
  { code: "TRY", symbol: "₺", name: "Turkish Lira" },
  { code: "TMT", symbol: "m", name: "Turkmenistan Manat" },
  { code: "TVD", symbol: "$", name: "Tuvaluan Dollar" },
  { code: "USD", symbol: "$", name: "US Dollar" },
  { code: "UGX", symbol: "USh", name: "Ugandan Shilling" },
  { code: "UAH", symbol: "₴", name: "Ukrainian Hryvnia" },
  { code: "AED", symbol: "د.إ", name: "United Arab Emirates Dirham" },
  { code: "UYU", symbol: "$", name: "Uruguayan Peso" },
  { code: "UZS", symbol: "so'm", name: "Uzbekistani Soʻm" },
  { code: "VUV", symbol: "Vt", name: "Vanuatu Vatu" },
  { code: "VES", symbol: "Bs.S.", name: "Venezuelan Bolívar Soberano" },
  { code: "VND", symbol: "₫", name: "Vietnamese Đồng" },
  { code: "XOF", symbol: "Fr", name: "West African CFA Franc" },
  { code: "YER", symbol: "﷼", name: "Yemeni Rial" },
  { code: "ZMW", symbol: "ZK", name: "Zambian Kwacha" },
  { code: "ZWB", symbol: "$", name: "Zimbabwean Bonds" },
];

export let CURRENCY = "RWF";
export let CURRENCY_SYMBOL = "RWF";

export function setActiveCurrency(code: string) {
  CURRENCY = code;
  CURRENCY_SYMBOL = currencies.find((c) => c.code === code)?.symbol ?? code;
}

/** Decimal places for a currency (ISO 4217 minor unit): RWF → 0, USD/KES → 2, KWD → 3. */
function minorUnits(code: string): number {
  try {
    return new Intl.NumberFormat("en-US", { style: "currency", currency: code }).resolvedOptions().maximumFractionDigits ?? 2;
  } catch {
    return 2;
  }
}

/**
 * Format an amount in the tenant's BASE currency e.g. "RWF 1,250,000" or "KSh 1,250.50".
 * With the default symbol this uses the base currency's own decimals, so a USD/KES business sees cents
 * and an RWF one doesn't. Amounts in any other currency go through `formatMoney(amount, code)` in
 * @/lib/money instead — never pass a foreign symbol here.
 */
export function fmtMoney(value: number | null | undefined, symbol = CURRENCY_SYMBOL): string {
  const v = Number(value ?? 0);
  const places = symbol === CURRENCY_SYMBOL ? minorUnits(CURRENCY) : 0;
  if (isNaN(v)) return `${symbol} 0`;
  return `${symbol} ${v.toLocaleString("en-US", { minimumFractionDigits: places, maximumFractionDigits: places })}`;
}
