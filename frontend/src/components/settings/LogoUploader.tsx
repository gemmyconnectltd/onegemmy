"use client";

import { useRef } from "react";
import { Building2, Loader2, Upload } from "lucide-react";
import { useAppConfig } from "@/lib/appConfig";
import { useCurrentTenant, useUploadMyTenantLogo } from "@/lib/api/hooks";

/** The business logo: a preview and an upload button. Shared by Settings › Appearance and the Get set up step's logo window. */
export function LogoUploader({ onUploaded, onError }: { onUploaded?: () => void; onError: (message: string | null) => void }) {
  const { logoUrl, setLogoUrl } = useAppConfig();
  const { data: tenant } = useCurrentTenant();
  const uploadLogo = useUploadMyTenantLogo();
  const fileInputRef = useRef<HTMLInputElement>(null);

  const upload = async (file: File) => {
    if (!tenant) return;
    onError(null);
    try {
      const res = await uploadLogo.mutateAsync({ id: tenant.id, file });
      setLogoUrl(res.data.logo_url);
      onUploaded?.();
    } catch {
      onError("Couldn't upload that logo. Use a PNG, JPEG or WEBP under 2MB.");
    }
  };

  return (
    <div className="flex items-center gap-4">
      <div className="w-16 h-16 rounded-xl border border-border bg-surface flex items-center justify-center overflow-hidden flex-shrink-0">
        {logoUrl ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img src={logoUrl} alt="Company logo" className="w-full h-full object-contain" />
        ) : (
          <Building2 size={22} className="text-muted" />
        )}
      </div>
      <button
        type="button"
        onClick={() => fileInputRef.current?.click()}
        disabled={uploadLogo.isPending || !tenant}
        className="flex items-center gap-2 px-4 py-2 border border-border rounded-lg text-[13px] font-semibold text-foreground hover:border-accent transition-colors disabled:opacity-50"
      >
        {uploadLogo.isPending ? <Loader2 size={14} className="animate-spin" /> : <Upload size={14} />}
        {logoUrl ? "Replace logo" : "Upload logo"}
      </button>
      <input
        ref={fileInputRef}
        type="file"
        accept="image/png,image/jpeg,image/webp"
        className="hidden"
        onChange={(e) => {
          const file = e.target.files?.[0];
          if (file) void upload(file);
          e.target.value = "";
        }}
      />
    </div>
  );
}
