"use client";

import { useState } from "react";
import { Send } from "lucide-react";
import { Drawer } from "@/components/ui/Drawer";
import { Button } from "@/components/ui/Button";
import { Field, Input } from "@/components/ui/Form";

export function PublishDialog({ open, onClose, onPublish, what = "this page" }: { open: boolean; onClose: () => void; onPublish: (note: string) => void; what?: string }) {
  const [note, setNote] = useState("");
  return (
    <Drawer open={open} onClose={onClose} side="center" size="md" title={`Publish ${what}?`} description="Visitors see it as soon as it is published. The previous version is kept and can be restored."
      footer={<div className="flex justify-end gap-2"><Button variant="secondary" onClick={onClose}>Cancel</Button><Button onClick={() => { onPublish(note); setNote(""); }}><Send size={14} /> Publish</Button></div>}>
      <div className="p-5"><Field label="What changed? (optional)" hint="Shown in the publishing history."><Input maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} /></Field></div>
    </Drawer>
  );
}

