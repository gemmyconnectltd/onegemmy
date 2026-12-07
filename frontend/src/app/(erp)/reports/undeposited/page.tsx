import { CashReports } from "@/components/cash/CashReports";

/** Business reports → Undeposited funds: the same reports as the Undeposited Funds section (which keeps its own Reports tab). */
export default function UndepositedFundsReportPage() {
  return <div className="min-w-0 space-y-4 md:space-y-5"><CashReports inBusinessReports /></div>;
}
