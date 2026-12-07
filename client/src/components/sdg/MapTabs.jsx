import { useState } from "react";
import PlaceMap from "./PlaceMap";
import { BhuvanMap } from "./BhuvanTab";

// The place map with a second tab for ISRO Bhuvan land cover around the same place.
export default function MapTabs(props) {
  const [tab, setTab] = useState("2d");
  return (
    <div>
      <div className="mb-3 inline-flex rounded-lg border border-ink-700/70 bg-ink-900/60 p-0.5">
        {[["2d", "2D map"], ["bhuvan", "Bhuvan (ISRO)"]].map(([id, l]) => (
          <button key={id} type="button" onClick={() => setTab(id)} className={`px-3 py-1.5 rounded-md text-[13px] font-medium ${tab === id ? "bg-ink-700 text-white" : "text-ink-300 hover:text-white"}`}>{l}</button>
        ))}
      </div>
      {tab === "2d" && <PlaceMap {...props} />}
      {tab === "bhuvan" && <BhuvanMap point={props.pt} radiusKm={props.radius} height={props.height ?? 380} />}
    </div>
  );
}
