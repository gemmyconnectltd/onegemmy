import { redirect } from "next/navigation";

/** Tax lives in its own Finance module now (Tax Management); old links land on its overview. */
export default function Page() { redirect("/tax"); }
