import { Mic, MicOff } from "lucide-react";
import { useSpeech } from "../lib/speech";
import { cn } from "./ui";

// Hold a conversation by voice: tap, speak, the words land in the box (you still press Send).
export function MicButton({ onText }: { onText: (text: string) => void }) {
  const { supported, listening, toggle, error } = useSpeech((t) => onText(t));
  if (!supported) return null;
  return (
    <button type="button" onClick={toggle} title={error ?? (listening ? "Stop listening" : "Speak (uses Google speech recognition)")}
      aria-label={listening ? "Stop voice input" : "Voice input"}
      className={cn("relative grid h-9 w-9 shrink-0 place-items-center rounded-xl border transition",
        listening ? "border-tier1 bg-tier1 text-white" : "border-line bg-paper text-muted hover:text-accent", error && "border-tier1/60")}>
      {listening && <span className="absolute inset-0 animate-ping rounded-xl bg-tier1/40" />}
      {error ? <MicOff size={15} /> : <Mic size={15} />}
    </button>
  );
}
