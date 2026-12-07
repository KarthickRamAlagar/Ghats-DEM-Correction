import { useState } from "react";
import { BarChart3, Scale, FileDown, Target } from "lucide-react";
import { generateMathsEvalPdf } from "./evaluation/mathsEvalPdf";
import MathsEngineBody from "./evaluation/MathsEngineBody";
import MathsVsMlBody from "./evaluation/MathsVsMlBody";
import SdgEvalBody from "./evaluation/SdgEvalBody";

// One Evaluation page, three sections. The Maths-versus-ML comparison lives here and nowhere else in the app.
const SECTIONS = [
  { id: "s1", label: "Maths engine", icon: BarChart3, text: "How physics and numerical optimisation correct CartoDEM, scored on ground the models never saw." },
  { id: "s2", label: "Maths versus ML", icon: Scale, text: "The Maths engine and a standard machine-learning arm, side by side on the same rows, strips and tuning method." },
  { id: "s3", label: "SDG engine", icon: Target, text: "Low-lying land from the raw and the corrected DEM, observed flood exposure, and what the recovery need means for households and the state." },
];

export default function EvaluationMetricsPage() {
  const [section, setSection] = useState("s1");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const download = async () => { setBusy(true); setErr(""); try { await generateMathsEvalPdf(); } catch (e) { setErr(`Could not build the report: ${e.message || e}`); } setBusy(false); };
  return (
    <div className="eval-page flex flex-col h-full w-full min-w-0 overflow-y-auto">
      <div className="w-full max-w-[1240px] mx-auto px-4 sm:px-8 py-7 sm:py-9">
        <header className="mb-7">
          <h1 className="text-[30px] leading-tight font-semibold text-white flex items-center gap-3">
            <BarChart3 size={24} className="text-signal-teal shrink-0" /> Model evaluation
          </h1>
          <p className="mt-2 text-[15px] text-ink-300 max-w-[72ch]">
            How well the elevation correction works over Tamil Nadu on ground it has never seen, and how it compares with other approaches.
          </p>
          <button onClick={download} disabled={busy} className="mt-4 inline-flex items-center gap-2 rounded-lg border border-signal-teal/50 bg-signal-teal/10 px-4 py-2 text-[13.5px] text-ink-100 hover:bg-signal-teal/20 disabled:opacity-60">
            <FileDown size={16} className="text-signal-teal" /> {busy ? "Building report..." : "Download evaluation report (PDF)"}
          </button>
          {err && <p className="mt-2 text-[13px] text-signal-red">{err}</p>}
        </header>

        <div className="mb-6">
          <div className="inline-flex rounded-xl border border-ink-700/70 bg-ink-900/60 p-1" role="tablist" aria-label="Evaluation sections">
            {SECTIONS.map((s, i) => (
              <button
                key={s.id}
                role="tab"
                aria-selected={section === s.id}
                onClick={() => setSection(s.id)}
                className={`px-5 py-2 rounded-lg text-[14px] transition-colors ${section === s.id ? "bg-signal-teal/15 text-ink-100 font-medium ring-1 ring-signal-teal/50" : "text-ink-400 hover:text-ink-200"}`}
              >
                <span className="text-ink-500 mr-2">{i + 1}</span>
                {s.label}
              </button>
            ))}
          </div>
          <p className="mt-2.5 text-[13.5px] text-ink-400">{SECTIONS.find((s) => s.id === section)?.text}</p>
        </div>

        {section === "s1" && <MathsEngineBody />}
        {section === "s2" && <MathsVsMlBody />}
        {section === "s3" && <SdgEvalBody />}
      </div>
    </div>
  );
}
