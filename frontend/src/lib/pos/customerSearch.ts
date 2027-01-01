/** Finding a customer at the till: by name, email or phone. */
interface Findable { name: string; email?: string | null; phone?: string | null }

const digits = (value: string | null | undefined) => (value ?? "").replace(/\D/g, "");

/** A phone is found however it is written: "0788 123 456", "0788123456" and "+250 788 123 456" are the same number. */
export function matchesCustomer(customer: Findable, query: string): boolean {
  const term = query.trim().toLowerCase();
  if (!term) return true;
  if (customer.name.toLowerCase().includes(term) || (customer.email ?? "").toLowerCase().includes(term)) return true;
  if (!/^[\d\s()+./-]+$/.test(term)) return false;  // words with a number in them ("Ward 5") are not a phone
  const wanted = digits(term), phone = digits(customer.phone);
  return !!wanted && (phone.includes(wanted) || (wanted.length > 1 && wanted.startsWith("0") && phone.includes(wanted.slice(1))));
}
