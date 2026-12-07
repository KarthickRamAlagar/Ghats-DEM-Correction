import { useCallback, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { X } from "lucide-react";
import SpinNumber from "./SpinNumber";
import { IndiaFlag } from "./Flags";

const fmt = (v) => Math.round(v).toLocaleString("en-IN");

// Defined at module level on purpose: a component defined inside AmountReveal gets a new identity on every render, so each time one number stopped
// (setDone) React rebuilt all four, and the digits started rolling again. That made the reveal take about 8 s and flash zeros.
const Row = ({ label, a, b, delay, money = true, bump }) => (
  <div className="rounded-2xl border border-signal-teal/40 bg-signal-teal/10 p-4">
    <div className="flex items-center gap-3 text-[15px] font-semibold text-white">{money && <IndiaFlag size={30} />} {label}</div>
    <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-white">
      {money && <span className="text-[26px] font-bold text-signal-teal" aria-hidden>₹</span>}<SpinNumber text={fmt(a)} size={30} delay={delay} onDone={bump} />
      <span className="text-ink-300">to</span>
      {money && <span className="text-[26px] font-bold text-signal-teal" aria-hidden>₹</span>}<SpinNumber text={fmt(b)} size={30} delay={delay + 120} onDone={bump} />
    </div>
  </div>
);

// The estimated need announced on top of a blurred page. The close button only appears once the numbers have stopped.
export default function AmountReveal({ need, households, onClose }) {
  const [done, setDone] = useState(0);
  const total = 2 + (households ? 2 : 0);
  const finished = done >= total;
  const btn = useRef(null);
  useEffect(() => {
    const prev = document.body.style.overflow; document.body.style.overflow = "hidden";
    const key = (e) => { if (e.key === "Escape" && finished) onClose(); else if (e.key === "Tab" && !finished) e.preventDefault(); };
    document.addEventListener("keydown", key, true);
    return () => { document.body.style.overflow = prev; document.removeEventListener("keydown", key, true); };
  }, [finished, onClose]);
  useEffect(() => { if (finished) btn.current?.focus(); }, [finished]);
  const bump = useCallback(() => setDone((n) => n + 1), []);
  return createPortal(
    <div className="fixed inset-0 z-[1000] flex items-center justify-center overflow-y-auto p-4" role="presentation" style={{ background: "rgba(8,12,18,0.78)", backdropFilter: "blur(10px)", WebkitBackdropFilter: "blur(10px)" }}>
      <div role="dialog" aria-modal="true" aria-labelledby="amt-title" className="my-auto w-full max-w-2xl rounded-3xl border border-signal-teal/40 bg-ink-900 p-6 shadow-2xl sm:p-8">
        <div className="flex items-start justify-between gap-4">
          <div>
            <h3 id="amt-title" className="text-[20px] font-semibold text-white">How much money is needed</h3>
            <p className="mt-1 text-[13px] text-ink-200">Estimated recovery need from flood exposure, run on the corrected elevation model, Tamil Nadu.</p>
          </div>
          {finished && <button ref={btn} type="button" onClick={onClose} aria-label="Close" className="inline-flex items-center gap-1.5 rounded-lg border border-ink-600 px-3 py-1.5 text-[13px] font-medium text-ink-100 hover:text-white"><X size={14} aria-hidden /> Close</button>}
        </div>
        <div className="mt-5 grid gap-4">
          {households && <Row label="Households exposed" a={households[0]} b={households[1]} delay={0} money={false} bump={bump} />}
          <Row label="Total in Indian rupees" a={need[0]} b={need[1]} delay={households ? 300 : 0} bump={bump} />
        </div>
        <p className="mt-4 text-[13px] text-ink-300">An estimate for planning, not a release decision and not a forecast. Relief cash plus crop input subsidy, low to high official unit amount.</p>
      </div>
    </div>, document.body);
}
