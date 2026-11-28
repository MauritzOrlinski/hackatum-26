import { useState } from "react";
import { Link, useSearchParams } from "react-router";

import { AoiMap } from "~/components/AoiMap";
import { RegionPanel } from "~/components/RegionPanel";
import { SidePanel } from "~/components/SidePanel";
import { HEAT_RAMP, WATER_STATUS } from "~/components/waterPointLayer";
import { fetchAois } from "~/lib/api";
import type { Route } from "./+types/home";

export function meta() {
  return [{ title: "Water point indicators" }];
}

export async function clientLoader() {
  return { aois: await fetchAois() };
}

export default function Home({ loaderData }: Route.ComponentProps) {
  const { aois } = loaderData;
  // /?site=<id> opens a site directly (links from the organisation pages)
  const [params] = useSearchParams();
  const [selected, setSelected] = useState<string | null>(params.get("site"));
  const [showWaterPoints, setShowWaterPoints] = useState(true);
  const [ngoOnly, setNgoOnly] = useState(false);
  const [district, setDistrict] = useState<{ lon: number; lat: number } | null>(
    null,
  );

  return (
    <main className="relative h-screen w-screen overflow-hidden">
      <AoiMap
        aois={aois}
        selectedPointId={selected}
        showWaterPoints={showWaterPoints}
        ngoOnly={ngoOnly}
        onSelect={(id) => {
          setDistrict(null);
          setSelected(id);
        }}
        onMapClick={(lon, lat) => {
          setSelected(null);
          setDistrict({ lon, lat });
        }}
      />

      <Link
        to="/ngos"
        className="absolute left-14 top-2.5 z-10 rounded bg-white/95 px-3 py-2 text-sm font-medium text-site shadow hover:underline"
      >
        Organisations and their impact →
      </Link>

      <div className="absolute bottom-8 left-3 z-10 rounded bg-white/95 px-3 py-2 text-xs shadow">
        <div className="flex items-center gap-2">
          <span className="inline-block h-3 w-3 rounded-full border-2 border-site bg-site/35" />
          Analysed site (well, mini-grid or forest project)
        </div>
        <div className="mt-1 flex items-center gap-2">
          <span className="inline-block h-3 w-3 rounded-full border-2 border-dashed border-control" />
          Its comparison ring
        </div>
        <label className="mt-2 flex items-center gap-2 border-t border-gray-200 pt-2 font-medium">
          <input
            type="checkbox"
            checked={showWaterPoints}
            onChange={(e) => setShowWaterPoints(e.target.checked)}
          />
          Water points (WPDx)
        </label>
        {showWaterPoints && (
          <>
            <label
              className="mt-1 flex items-center gap-2"
              title="Hides points built by government bodies, or reported by the Ministry with no named builder"
            >
              <input
                type="checkbox"
                checked={ngoOnly}
                onChange={(e) => setNgoOnly(e.target.checked)}
              />
              NGO only (hide government points)
            </label>
            {WATER_STATUS.map((s) => (
              <div key={s.id} className="mt-1 flex items-center gap-2">
                <span
                  className="inline-block h-2.5 w-2.5 rounded-full"
                  style={{ backgroundColor: s.color }}
                />
                {s.label}
              </div>
            ))}
            <div className="mt-2">
              <div
                className="h-2 w-full rounded"
                style={{
                  background: `linear-gradient(to right, ${HEAT_RAMP.map(([, c]) => c).join(", ")})`,
                }}
              />
              <div className="mt-0.5 flex justify-between text-gray-600">
                <span>fewer points</span>
                <span>more points</span>
              </div>
            </div>
          </>
        )}
        {aois.features.length === 0 && (
          <p className="mt-2 text-gray-600">
            No AOIs yet. Run: uv run pipeline load-aois
          </p>
        )}
        {aois.features.length > 0 && !selected && (
          <p className="mt-2 text-gray-600">
            Click a blue site for time series. Click anywhere else for the
            district. Zoom in to see single water points.
          </p>
        )}
      </div>

      {district && !selected && (
        <RegionPanel
          lon={district.lon}
          lat={district.lat}
          onClose={() => setDistrict(null)}
        />
      )}
      {selected && (
        <SidePanel
          pointId={selected}
          sector={
            aois.features.find((f) => f.properties.parent_point_id === selected)
              ?.properties.sector ?? "water"
          }
          onClose={() => setSelected(null)}
        />
      )}
    </main>
  );
}
