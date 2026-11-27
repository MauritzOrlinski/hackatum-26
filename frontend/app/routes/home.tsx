import { useState } from "react";

import { AoiMap } from "~/components/AoiMap";
import { SidePanel } from "~/components/SidePanel";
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
  const [selected, setSelected] = useState<string | null>(null);

  return (
    <main className="relative h-screen w-screen overflow-hidden">
      <AoiMap aois={aois} selectedPointId={selected} onSelect={setSelected} />

      <div className="absolute bottom-8 left-3 z-10 rounded bg-white/95 px-3 py-2 text-xs shadow">
        <div className="flex items-center gap-2">
          <span className="inline-block h-3 w-3 rounded-full border-2 border-site bg-site/35" />
          Site (1 km around the water point)
        </div>
        <div className="mt-1 flex items-center gap-2">
          <span className="inline-block h-3 w-3 rounded-full border-2 border-dashed border-control" />
          Control ring (2–5 km)
        </div>
        {aois.features.length === 0 && (
          <p className="mt-2 text-gray-600">No AOIs yet. Run: uv run pipeline load-aois</p>
        )}
        {aois.features.length > 0 && !selected && (
          <p className="mt-2 text-gray-600">Click a site to see its time series.</p>
        )}
      </div>

      {selected && <SidePanel pointId={selected} onClose={() => setSelected(null)} />}
    </main>
  );
}
