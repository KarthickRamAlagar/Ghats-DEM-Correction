import View3D from "./View3D";

// Kept for older imports: the 3D view of a place (same component as the ML prototype).
export default function Scene3D({ lat, lon, radiusKm, rise, mode, defaultLayer }) {
  return <View3D point={{ lat, lng: lon }} rise={rise} mode={mode} defaultLayer={defaultLayer} seedRadius={radiusKm} />;
}
