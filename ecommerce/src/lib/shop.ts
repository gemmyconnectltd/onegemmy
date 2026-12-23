import { cache } from "react";
import { serverGet, type Shop } from "@/lib/api";

/** The shop for this request (fetched once per render). null = unknown or closed. */
export const getShop = cache((slug: string) => serverGet<Shop>(encodeURIComponent(slug)));
