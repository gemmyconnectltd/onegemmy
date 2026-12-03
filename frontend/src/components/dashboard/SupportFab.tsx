"use client";

import { useEffect, useState } from "react";
import { Menu } from "@base-ui/react/menu";
import { Drawer } from "@/components/ui/Drawer";
import { LifeBuoy, Sparkles } from "lucide-react";
import { AI_STATE_EVENT, ASK_AI_EVENT, SUPPORT_WHATSAPP_URL } from "@/lib/support";

// A quiet, small button: white with the brand icon, so it never competes with the page or hides what is under it for long.
const QUIET = "flex items-center justify-center rounded-full border border-border bg-card/95 text-accent shadow-md backdrop-blur transition-colors hover:border-accent hover:bg-card focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent data-popup-open:border-accent";
const ROW = "flex min-h-11 w-full items-center gap-3 px-3.5 py-2 text-left text-sm outline-none data-highlighted:bg-surface";

function WhatsAppIcon({ size = 24 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="currentColor" aria-hidden>
      <path d="M17.47 14.38c-.3-.15-1.76-.87-2.03-.97-.27-.1-.47-.15-.67.15-.2.3-.77.97-.94 1.17-.17.2-.35.22-.65.07-.3-.15-1.26-.46-2.4-1.48-.89-.79-1.49-1.77-1.66-2.07-.17-.3-.02-.46.13-.61.14-.13.3-.35.45-.52.15-.17.2-.3.3-.5.1-.2.05-.37-.03-.52-.07-.15-.67-1.62-.92-2.22-.24-.58-.49-.5-.67-.51h-.57c-.2 0-.52.07-.8.37-.27.3-1.04 1.02-1.04 2.48s1.07 2.88 1.22 3.08c.15.2 2.1 3.2 5.08 4.49.71.31 1.26.49 1.7.63.71.23 1.36.2 1.87.12.57-.08 1.76-.72 2.01-1.41.25-.7.25-1.29.17-1.41-.07-.12-.27-.2-.57-.35zM12.04 21.5a9.43 9.43 0 0 1-4.8-1.31l-.34-.2-3.57.94.95-3.48-.22-.36a9.45 9.45 0 0 1-1.45-5.03c0-5.22 4.25-9.47 9.48-9.47 2.53 0 4.9.99 6.69 2.78a9.4 9.4 0 0 1 2.77 6.7c0 5.22-4.25 9.47-9.51 9.47zM12.04 0C5.46 0 .1 5.35.1 11.93c0 2.1.55 4.15 1.6 5.96L0 24l6.27-1.64a11.9 11.9 0 0 0 5.77 1.47h.01c6.58 0 11.93-5.35 11.93-11.93 0-3.19-1.24-6.19-3.5-8.44A11.86 11.86 0 0 0 12.04 0z" />
    </svg>
  );
}

/** Help in the top bar on desktop: "Ask Pesaa AI" and "Chat with us on WhatsApp" in a small menu. Nothing floats over the page,
 *  so table actions at the screen's edge are never covered. `ai={false}` leaves only WhatsApp (the platform admin console has no
 *  business data to ask about). */
export function SupportMenu({ ai = true }: { ai?: boolean }) {
  return (
    <Menu.Root modal={false}>
      <Menu.Trigger aria-label="Help and support" title="Help and support"
        className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg text-muted hover:bg-surface focus-visible:outline-2 focus-visible:outline-accent data-popup-open:bg-surface data-popup-open:text-accent sm:h-11 sm:w-11"><LifeBuoy size={18} aria-hidden /></Menu.Trigger>
      <Menu.Portal><Menu.Positioner side="bottom" align="end" sideOffset={6} className="z-50">
        <Menu.Popup className="w-64 rounded-xl border border-border bg-card py-1.5 text-foreground shadow-lg outline-none">
          {ai && <Menu.Item className={ROW} onClick={() => window.dispatchEvent(new CustomEvent(ASK_AI_EVENT))}><Sparkles size={18} className="text-accent" aria-hidden /><span><span className="block font-semibold">Ask Pesaa AI</span><span className="block text-xs text-muted">Questions about your business</span></span></Menu.Item>}
          <Menu.LinkItem render={<a href={SUPPORT_WHATSAPP_URL} target="_blank" rel="noopener noreferrer" />} className={ROW}>
            <span className="text-[#25D366]"><WhatsAppIcon size={18} /></span><span><span className="block font-semibold">Chat with us</span><span className="block text-xs text-muted">Pesaa support on WhatsApp</span></span>
          </Menu.LinkItem>
        </Menu.Popup>
      </Menu.Positioner></Menu.Portal>
    </Menu.Root>
  );
}

/** Phones: one small help button in the corner opens the same two actions in a short sheet. It steps aside while the assistant
 *  is open. Desktop uses `SupportMenu` in the top bar instead. */
export function SupportFab({ ai = true }: { ai?: boolean }) {
  const [supportOpen, setSupportOpen] = useState(false);
  const [aiOpen, setAiOpen] = useState(false);

  useEffect(() => {
    const onState = (e: Event) => setAiOpen(!!(e as CustomEvent<{ open: boolean }>).detail?.open);
    window.addEventListener(AI_STATE_EVENT, onState);
    return () => window.removeEventListener(AI_STATE_EVENT, onState);
  }, []);

  if (aiOpen) return null;
  const askAi = () => window.dispatchEvent(new CustomEvent(ASK_AI_EVENT));
  return (
    <>
    {/* Phones: the same button opens a short sheet */}
    <button type="button" onClick={() => setSupportOpen(true)} aria-label="Open help and support" className={`${QUIET} fixed bottom-[calc(var(--erp-nav-clearance,0px)+0.75rem)] right-3 z-30 h-11 w-11 lg:hidden`}><LifeBuoy size={20} aria-hidden /></button>
    <Drawer open={supportOpen} onClose={() => setSupportOpen(false)} side="bottom" title="Help & support"><div className="space-y-2 p-4">{ai && <button className="flex min-h-11 w-full items-center gap-3 rounded-lg px-3 text-sm font-semibold hover:bg-surface" onClick={() => { setSupportOpen(false); askAi(); }}><Sparkles size={20} className="text-accent" />Ask Pesaa AI</button>}<a className="flex min-h-11 items-center gap-3 rounded-lg px-3 text-sm font-semibold hover:bg-surface" href={SUPPORT_WHATSAPP_URL} target="_blank" rel="noopener noreferrer"><WhatsAppIcon size={20} />Chat with us on WhatsApp</a></div></Drawer>
    </>
  );
}
