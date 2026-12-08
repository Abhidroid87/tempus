import { useEffect, useRef, useState } from "react";

// Voice input via the browser's speech recognition (Chrome/Edge use Google's service: your audio is
// sent to Google for transcription; Firefox has no support, so the mic button hides itself).
type Rec = { lang: string; interimResults: boolean; continuous: boolean; start(): void; stop(): void;
  onresult: ((e: { results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal: boolean }> }) => void) | null;
  onend: (() => void) | null; onerror: ((e: { error: string }) => void) | null };
const Ctor = (): (new () => Rec) | undefined =>
  (window as unknown as { SpeechRecognition?: new () => Rec; webkitSpeechRecognition?: new () => Rec }).SpeechRecognition
  ?? (window as unknown as { webkitSpeechRecognition?: new () => Rec }).webkitSpeechRecognition;

export function useSpeech(onText: (text: string, final: boolean) => void) {
  const [listening, setListening] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const rec = useRef<Rec | null>(null);
  const supported = typeof window !== "undefined" && !!Ctor();
  useEffect(() => () => rec.current?.stop(), []);
  const toggle = () => {
    if (listening) { rec.current?.stop(); return; }
    const C = Ctor();
    if (!C) return;
    const r = new C();
    r.lang = navigator.language || "en-US";
    r.interimResults = true;
    r.continuous = false;
    r.onresult = (e) => {
      const parts = Array.from(e.results);
      onText(parts.map((x) => x[0].transcript).join(" "), parts.every((x) => x.isFinal));
    };
    r.onerror = (e) => { setError(e.error === "not-allowed" ? "Microphone blocked: allow it in the browser" : e.error); setListening(false); };
    r.onend = () => setListening(false);
    rec.current = r;
    setError(null);
    setListening(true);
    r.start();
  };
  return { supported, listening, toggle, error };
}
