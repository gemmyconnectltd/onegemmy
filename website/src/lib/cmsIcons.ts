import type { LucideIcon } from "lucide-react";
import {
  ArrowUpRight, BarChart3, BookOpen, Boxes, Building2, Calculator, CalendarDays, Car, ChartNoAxesCombined, CircleCheck, ClipboardList, Clock,
  Coins, CreditCard, Factory, FileText, Globe2, HandCoins, Handshake, Heart, Hotel, Layers3, LayoutGrid, LifeBuoy, Lock, Mail, MapPin, Monitor,
  Package, Pill, Receipt, RefreshCw, ShieldCheck, ShoppingBag, ShoppingBasket, ShoppingCart, Smartphone, Sprout, Store, Target, TrendingUp, Truck,
  UserRoundCog, Users, Utensils, Wallet, WifiOff, Wrench, KeyRound, Languages, Check, HelpCircle,
} from "lucide-react";

/** The icons a CMS editor may choose (by name). Anything else shows the generic arrow. */
export const CMS_ICONS: Record<string, LucideIcon> = {
  ArrowUpRight, BarChart3, BookOpen, Boxes, Building2, Calculator, CalendarDays, Car, ChartNoAxesCombined, CircleCheck, ClipboardList, Clock,
  Coins, CreditCard, Factory, FileText, Globe2, HandCoins, Handshake, Heart, Hotel, Layers3, LayoutGrid, LifeBuoy, Lock, Mail, MapPin, Monitor,
  Package, Pill, Receipt, RefreshCw, ShieldCheck, ShoppingBag, ShoppingBasket, ShoppingCart, Smartphone, Sprout, Store, Target, TrendingUp, Truck,
  UserRoundCog, Users, Utensils, Wallet, WifiOff, Wrench, KeyRound, Languages, Check, HelpCircle,
};

export function cmsIcon(name: string | null | undefined): LucideIcon {
  return (name && CMS_ICONS[name]) || ArrowUpRight;
}
