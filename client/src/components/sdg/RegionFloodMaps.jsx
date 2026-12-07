import { useQuery } from "@tanstack/react-query";
import { MapContainer, TileLayer, ImageOverlay } from "react-leaflet";
import "leaflet/dist/leaflet.css";
import { DARK_BASEMAP_URL, DARK_BASEMAP_ATTRIBUTION } from "../ImageryOverlayLayer";
import { fetchRegionMaps, fmtInt, NO_DATA } from "../../lib/sdgApi";
import { Banner } from "./Ui";

// The observed flood frequency of the four mapped Tamil Nadu flood areas (Copernicus GFM, Sentinel-1). Elsewhere there is no data, not zero.
export default function RegionFloodMaps() {
  const q = useQuery({ queryKey: ["sdg-region-maps"], queryFn: fetchRegionMaps, retry: 0 });
  if (q.isLoading) return <div className="text-[13px] text-ink-300">Loading flood maps...</div>;
  if (q.isError) return <Banner tone="amber">{q.error.message}</Banner>;
  const areas = q.data?.areas ?? [];
  return (
    <div>
      <p className="text-[13px] text-ink-200 max-w-3xl leading-relaxed">{q.data?.note} The brighter the blue, the more often the place was seen under water. Anywhere outside these four areas is No data, not zero.</p>
      <div className="mt-4 grid grid-cols-1 lg:grid-cols-2 gap-4">
        {areas.map((a) => (
          <div key={a.id} className="rounded-xl border border-ink-700/60 bg-ink-900/50 overflow-hidden">
            <div className="px-4 pt-3 pb-2">
              <div className="text-[14px] font-medium text-white">{a.label}</div>
              <div className="text-[13px] text-ink-300">{a.error ? a.error : `Seen flooded: ${fmtInt(a.flooded_km2)} km² of ${fmtInt(a.area_km2)} km² mapped`}{a.legend ? ` · ${a.legend}` : ""}</div>
            </div>
            {a.bbox && a.image ? (
              <div className="h-[300px] isolate">
                <MapContainer bounds={[[a.bbox[1], a.bbox[0]], [a.bbox[3], a.bbox[2]]]} zoomControl attributionControl={false} style={{ width: "100%", height: "100%", background: "#08090b" }}>
                  <TileLayer url={DARK_BASEMAP_URL} attribution={DARK_BASEMAP_ATTRIBUTION} />
                  <ImageOverlay url={a.image} bounds={[[a.bbox[1], a.bbox[0]], [a.bbox[3], a.bbox[2]]]} opacity={0.9} />
                </MapContainer>
              </div>
            ) : <div className="px-4 pb-4 text-[13px] text-ink-400">{NO_DATA}</div>}
          </div>
        ))}
      </div>
    </div>
  );
}
