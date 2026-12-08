import { useMyEntitlements } from "@/lib/api/hooks";

/** Whether this business sells at wholesale: a per-business switch Pesaa turns on in the admin portal, off by default.
 *  Off = no wholesale prices, POS Retail/Wholesale switch, wholesale customer type or channel split anywhere. */
export const useWholesaleEnabled = () => useMyEntitlements().data?.features?.wholesale === true;
