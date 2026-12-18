import React, { useState } from "react";
import { CURATED_LOCATIONS } from "../../lib/locationService";
import type { CuratedLocation } from "../../types/locationWeather";

export function ManualLocationForm({
  focusRing,
  onSelectCurated,
  onSelectCoordinates,
  onSetLabelOnly,
  onDone,
}: {
  focusRing: string;
  onSelectCurated: (
    preset: CuratedLocation,
    authorizeWeather?: boolean,
  ) => void;
  onSelectCoordinates: (
    latitude: number,
    longitude: number,
    options?: { label?: string; authorizeWeather?: boolean },
  ) => Promise<void>;
  onSetLabelOnly: (label: string) => void;
  onDone: () => void;
}) {
  const [manualMode, setManualMode] = useState<"curated" | "coords" | "label">(
    "curated",
  );
  const [selectedPresetId, setSelectedPresetId] = useState(
    CURATED_LOCATIONS[0].id,
  );
  const [latInput, setLatInput] = useState("");
  const [lngInput, setLngInput] = useState("");
  const [labelInput, setLabelInput] = useState("");
  const [manualError, setManualError] = useState<string | null>(null);

  const handleManualSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setManualError(null);
    if (manualMode === "curated") {
      const preset = CURATED_LOCATIONS.find((c) => c.id === selectedPresetId);
      if (preset) {
        onSelectCurated(preset, true);
        onDone();
      }
      return;
    }
    if (manualMode === "coords") {
      const lat = Number(latInput);
      const lng = Number(lngInput);
      if (
        !latInput.trim() ||
        !lngInput.trim() ||
        !Number.isFinite(lat) ||
        !Number.isFinite(lng) ||
        lat < -90 ||
        lat > 90 ||
        lng < -180 ||
        lng > 180
      ) {
        setManualError(
          "Enter finite coordinates: latitude [-90, 90], longitude [-180, 180].",
        );
        return;
      }
      await onSelectCoordinates(lat, lng, {
        label: labelInput.trim() || undefined,
        authorizeWeather: true,
      });
      setLabelInput("");
      onDone();
      return;
    }
    if (!labelInput.trim()) {
      setManualError("Enter a city or region label.");
      return;
    }
    onSetLabelOnly(labelInput);
    setLabelInput("");
    onDone();
  };

  return (
    <form
      onSubmit={(e) => void handleManualSubmit(e)}
      className="rounded-2xl border border-hairline bg-card/75 p-4 space-y-3 text-xs"
    >
      <div className="flex flex-wrap items-center gap-2">
        <button
          type="button"
          aria-pressed={manualMode === "curated"}
          onClick={() => {
            setManualError(null);
            setManualMode("curated");
          }}
          className={`rounded-lg px-2.5 py-1 border ${manualMode === "curated" ? "border-glow bg-glow/15 text-glow" : "border-hairline text-muted-foreground"} ${focusRing}`}
        >
          Verified City Presets
        </button>
        <button
          type="button"
          aria-pressed={manualMode === "coords"}
          onClick={() => {
            setManualError(null);
            setManualMode("coords");
          }}
          className={`rounded-lg px-2.5 py-1 border ${manualMode === "coords" ? "border-glow bg-glow/15 text-glow" : "border-hairline text-muted-foreground"} ${focusRing}`}
        >
          Coordinates
        </button>
        <button
          type="button"
          aria-pressed={manualMode === "label"}
          onClick={() => {
            setManualError(null);
            setManualMode("label");
          }}
          className={`rounded-lg px-2.5 py-1 border ${manualMode === "label" ? "border-glow bg-glow/15 text-glow" : "border-hairline text-muted-foreground"} ${focusRing}`}
        >
          Label Only (No Weather)
        </button>
      </div>

      {manualMode === "curated" && (
        <div className="flex flex-wrap items-end gap-2">
          <label className="space-y-1 flex-1 min-w-[200px]">
            <span>Select verified location</span>
            <select
              aria-label="Verified city preset"
              value={selectedPresetId}
              onChange={(e) => setSelectedPresetId(e.target.value)}
              className={`w-full rounded-xl border border-hairline bg-background px-3 py-2 ${focusRing}`}
            >
              {CURATED_LOCATIONS.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.label}
                </option>
              ))}
            </select>
          </label>
          <button
            type="submit"
            className={`rounded-xl bg-glow px-4 py-2 font-semibold text-black ${focusRing}`}
          >
            Apply Location
          </button>
        </div>
      )}

      {manualMode === "coords" && (
        <div className="grid gap-2 sm:grid-cols-4 items-end">
          <label className="space-y-1">
            <span>Latitude (-90..90)</span>
            <input
              aria-label="Manual latitude"
              value={latInput}
              onChange={(e) => setLatInput(e.target.value)}
              placeholder="12.97"
              className={`w-full rounded-xl border border-hairline bg-background px-3 py-2 ${focusRing}`}
            />
          </label>
          <label className="space-y-1">
            <span>Longitude (-180..180)</span>
            <input
              aria-label="Manual longitude"
              value={lngInput}
              onChange={(e) => setLngInput(e.target.value)}
              placeholder="77.59"
              className={`w-full rounded-xl border border-hairline bg-background px-3 py-2 ${focusRing}`}
            />
          </label>
          <label className="space-y-1">
            <span>Optional label</span>
            <input
              aria-label="Manual location optional label"
              value={labelInput}
              onChange={(e) => setLabelInput(e.target.value)}
              placeholder="Campus / Home"
              className={`w-full rounded-xl border border-hairline bg-background px-3 py-2 ${focusRing}`}
            />
          </label>
          <button
            type="submit"
            className={`rounded-xl bg-glow px-4 py-2 font-semibold text-black ${focusRing}`}
          >
            Apply Coordinates
          </button>
        </div>
      )}

      {manualMode === "label" && (
        <div className="flex flex-wrap items-end gap-2">
          <label className="space-y-1 flex-1 min-w-[200px]">
            <span>
              City or region label (displays label without fabricating weather)
            </span>
            <input
              aria-label="Manual city label"
              value={labelInput}
              onChange={(e) => setLabelInput(e.target.value)}
              placeholder="e.g. Mysuru"
              className={`w-full rounded-xl border border-hairline bg-background px-3 py-2 ${focusRing}`}
            />
          </label>
          <button
            type="submit"
            className={`rounded-xl bg-glow px-4 py-2 font-semibold text-black ${focusRing}`}
          >
            Set Label Only
          </button>
        </div>
      )}

      {manualError && (
        <p role="alert" className="text-destructive">
          {manualError}
        </p>
      )}
    </form>
  );
}
