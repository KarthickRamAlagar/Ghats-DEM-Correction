import { useState } from "react";
import { Volume2, Square } from "lucide-react";

// Reads a plain sentence with the browser's own voice. Hidden when the browser has none.
export default function ReadAloud({ text }) {
  const [on, setOn] = useState(false);
  if (typeof window === "undefined" || !("speechSynthesis" in window) || !text) return null;
  const go = () => {
    const s = window.speechSynthesis;
    if (on) { s.cancel(); setOn(false); return; }
    const u = new SpeechSynthesisUtterance(text);
    u.lang = "en-IN"; u.onend = () => setOn(false); u.onerror = () => setOn(false);
    s.cancel(); s.speak(u); setOn(true);
  };
  return <button type="button" onClick={go} aria-pressed={on} className="inline-flex items-center gap-1.5 rounded-md border border-ink-600 px-2.5 py-1 text-[12.5px] text-ink-200 hover:text-white">{on ? <Square size={12} /> : <Volume2 size={13} />}{on ? "Stop" : "Read aloud"}</button>;
}
