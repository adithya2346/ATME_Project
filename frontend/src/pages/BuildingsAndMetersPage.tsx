import { useEffect, useState } from "react";
import { Building2, CheckCircle2, Database, Gauge, Radio } from "lucide-react";
import { HistoricalCatalogDataset, V1Building, api } from "../lib/api";

export interface BuildingsAndMetersPageProps {
  token: string;
  buildings: V1Building[];
  selectedBuilding: V1Building | undefined;
  meters: Array<Record<string, unknown>>;
  onSelectBuilding: (bid: string) => void;
  onRefreshAll: () => Promise<void>;
}

export default function BuildingsAndMetersPage({
  token,
  buildings,
  selectedBuilding,
  meters,
  onSelectBuilding,
  onRefreshAll,
}: BuildingsAndMetersPageProps) {
  const [newBldId, setNewBldId] = useState("");
  const [newBldName, setNewBldName] = useState("");
  const [newBldCat, setNewBldCat] = useState("Residential");
  const [newBldTz, setNewBldTz] = useState("UTC");
  const [newBldArea, setNewBldArea] = useState("");

  const [catalog, setCatalog] = useState<HistoricalCatalogDataset[]>([]);
  const [blockedArchives, setBlockedArchives] = useState<Array<{ dataset_id: string; dataset_name: string; status: string; reason: string }>>([]);
  const [impDataset, setImpDataset] = useState("bdg2_multisite");
  const [impSourceBld, setImpSourceBld] = useState("Hog_education_Casandra");
  const [impTargetBld, setImpTargetBld] = useState("");
  const [impHours, setImpHours] = useState(720);
  const [impPreview, setImpPreview] = useState<Record<string, unknown> | null>(null);

  const [meterId, setMeterId] = useState("");
  const [meterInterval, setMeterInterval] = useState(3600);
  const [csvText, setCsvText] = useState("timestamp,kwh,temperature_c\n2026-01-01T00:00:00Z,14.5,18.2\n");
  const [csvIsTest, setCsvIsTest] = useState(true);

  const [gwProto, setGwProto] = useState<"modbus_tcp" | "mqtt_tcp" | "http_json">("modbus_tcp");
  const [gwEndpoint, setGwEndpoint] = useState("127.0.0.1:502");
  const [gwResult, setGwResult] = useState<Record<string, unknown> | null>(null);

  const [feedback, setFeedback] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [classifyResult, setClassifyResult] = useState<Record<string, unknown> | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api
      .historicalCatalog(token)
      .then((res) => {
        setCatalog(res.datasets);
        setBlockedArchives(res.external_blocked);
        if (res.datasets.length && res.datasets[0].facilities.length) {
          setImpDataset(res.datasets[0].dataset_id);
          setImpSourceBld(res.datasets[0].facilities[0].building_id);
        }
      })
      .catch(() => {});
  }, [token]);

  const activeDs = catalog.find((d) => d.dataset_id === impDataset);

  const runImport = async (dryRun: boolean) => {
    setBusy(true);
    setErr(null);
    setFeedback(null);
    try {
      const res = await api.historicalImport(token, {
        dataset_id: impDataset,
        source_building_id: impSourceBld,
        target_building_id: impTargetBld.trim() || undefined,
        limit_hours: impHours,
        dry_run: dryRun,
      });
      setImpPreview(res);
      if (!dryRun) {
        const target = String(res.target_building_id || impSourceBld);
        setFeedback(`Imported ${String(res.new_rows)} verified historical hours into ${target} (provenance: HISTORICAL DATA).`);
        await onRefreshAll();
        onSelectBuilding(target);
      }
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      {(feedback || err) && (
        <div
          role={err ? "alert" : "status"}
          className={`rounded-2xl border px-4 py-3 text-xs ${
            err ? "border-destructive/40 bg-destructive/10 text-destructive" : "border-glow/40 bg-glow/10 text-glow"
          }`}
        >
          {err || feedback}
        </div>
      )}

      <div className="grid gap-5 lg:grid-cols-2">
        <div className="glass-panel rounded-3xl p-5 space-y-4">
          <div className="flex items-center gap-2">
            <Building2 className="size-4 text-glow" />
            <h2 className="text-base font-semibold">Organization Buildings</h2>
          </div>
          <div className="max-h-56 overflow-y-auto space-y-2">
            {buildings.map((b) => (
              <div
                key={b.building_id}
                className={`flex items-center justify-between gap-2 rounded-2xl border p-3 text-xs ${
                  selectedBuilding?.building_id === b.building_id ? "border-glow/50 bg-glow/10" : "border-hairline bg-card/50"
                }`}
              >
                <button type="button" onClick={() => onSelectBuilding(b.building_id)} className="text-left flex-1">
                  <div className="font-semibold text-foreground">{b.display_name}</div>
                  <div className="text-muted-foreground">
                    {b.building_id} · {b.building_category} · {b.history_hours}h · Level {b.forecasting_level}
                  </div>
                </button>
                <button
                  type="button"
                  onClick={async () => {
                    setErr(null);
                    try {
                      const c = await api.classifyBuilding(token, b.building_id);
                      setClassifyResult(c);
                    } catch (e) {
                      setErr((e as Error).message);
                    }
                  }}
                  className="rounded-lg border border-hairline px-2.5 py-1 hover:border-glow/40"
                >
                  Auto-Classify
                </button>
              </div>
            ))}
          </div>

          {classifyResult && (
            <div className="rounded-2xl border border-hairline bg-card/70 p-3 text-xs">
              <div>
                Classifier top prediction: <strong>{String(classifyResult.predicted_category)}</strong> (confidence {String(classifyResult.confidence)}).
              </div>
              {Boolean(classifyResult.requires_confirmation) && (
                <div className="text-amber mt-1">Low confidence (&lt;0.55) triggered UNKNOWN abstention; verify building category manually.</div>
              )}
            </div>
          )}

          <form
            className="grid gap-2.5 border-t border-hairline pt-4 sm:grid-cols-2"
            onSubmit={async (e) => {
              e.preventDefault();
              setErr(null);
              try {
                await api.registerBuilding(token, {
                  building_id: newBldId.trim(),
                  display_name: newBldName.trim(),
                  building_category: newBldCat,
                  timezone: newBldTz.trim() || "UTC",
                  floor_area_m2: newBldArea ? Number(newBldArea) : undefined,
                });
                setFeedback(`Registered building '${newBldId.trim()}'.`);
                setNewBldId("");
                setNewBldName("");
                await onRefreshAll();
              } catch (ex) {
                setErr((ex as Error).message);
              }
            }}
          >
            <input required placeholder="Building ID (e.g. Hostel_North)" value={newBldId} onChange={(e) => setNewBldId(e.target.value)} className="rounded-xl border border-hairline bg-background px-3 py-2 text-xs" />
            <input required placeholder="Display Name" value={newBldName} onChange={(e) => setNewBldName(e.target.value)} className="rounded-xl border border-hairline bg-background px-3 py-2 text-xs" />
            <select value={newBldCat} onChange={(e) => setNewBldCat(e.target.value)} className="rounded-xl border border-hairline bg-background px-3 py-2 text-xs">
              <option>Residential</option>
              <option>Commercial</option>
              <option>Education</option>
              <option>Industrial</option>
              <option>Unknown</option>
            </select>
            <input placeholder="Floor Area m2 (optional)" type="number" min="1" value={newBldArea} onChange={(e) => setNewBldArea(e.target.value)} className="rounded-xl border border-hairline bg-background px-3 py-2 text-xs" />
            <input placeholder="Timezone (e.g. Asia/Kolkata)" value={newBldTz} onChange={(e) => setNewBldTz(e.target.value)} className="rounded-xl border border-hairline bg-background px-3 py-2 text-xs" />
            <button type="submit" className="rounded-xl bg-glow px-3 py-2 text-xs font-semibold text-black hover:opacity-90">
              Register Building
            </button>
          </form>
        </div>

        <div className="glass-panel rounded-3xl p-5 space-y-4">
          <div className="flex items-center gap-2">
            <Database className="size-4 text-glow" />
            <h2 className="text-base font-semibold">Guided Historical Dataset Importer</h2>
          </div>
          <p className="text-xs text-muted-foreground">
            Import authentic public research datasets (BDG2, UCI Household, UCI Steel) directly into PostgreSQL with `HISTORICAL DATA` provenance.
          </p>
          <div className="grid gap-2.5 sm:grid-cols-2 text-xs">
            <label className="space-y-1">
              <span>Dataset Source</span>
              <select
                value={impDataset}
                onChange={(e) => {
                  const did = e.target.value;
                  setImpDataset(did);
                  const ds = catalog.find((d) => d.dataset_id === did);
                  if (ds?.facilities.length) setImpSourceBld(ds.facilities[0].building_id);
                  setImpPreview(null);
                }}
                className="w-full rounded-xl border border-hairline bg-background px-3 py-2"
              >
                {catalog.map((d) => (
                  <option key={d.dataset_id} value={d.dataset_id}>
                    {d.dataset_name} ({d.facility_count} facilities)
                  </option>
                ))}
              </select>
            </label>
            <label className="space-y-1">
              <span>Verified Facility</span>
              <select value={impSourceBld} onChange={(e) => setImpSourceBld(e.target.value)} className="w-full rounded-xl border border-hairline bg-background px-3 py-2">
                {(activeDs?.facilities ?? []).map((f) => (
                  <option key={f.building_id} value={f.building_id}>
                    {f.building_id} ({f.category}, {f.observations}h)
                  </option>
                ))}
              </select>
            </label>
            <label className="space-y-1">
              <span>Custom Target ID (optional)</span>
              <input placeholder="Leave blank for source ID" value={impTargetBld} onChange={(e) => setImpTargetBld(e.target.value)} className="w-full rounded-xl border border-hairline bg-background px-3 py-2" />
            </label>
            <label className="space-y-1">
              <span>Hours Window (max 25,000)</span>
              <input type="number" min="24" max="25000" value={impHours} onChange={(e) => setImpHours(Number(e.target.value))} className="w-full rounded-xl border border-hairline bg-background px-3 py-2" />
            </label>
          </div>

          <div className="flex flex-wrap gap-2">
            <button type="button" disabled={busy || !catalog.length} onClick={() => runImport(true)} className="rounded-xl border border-hairline px-3.5 py-2 text-xs hover:bg-card disabled:opacity-40">
              Preview (Dry Run)
            </button>
            <button type="button" disabled={busy || !catalog.length} onClick={() => runImport(false)} className="inline-flex items-center gap-1.5 rounded-xl bg-glow px-4 py-2 text-xs font-semibold text-black hover:opacity-90 disabled:opacity-40">
              <CheckCircle2 className="size-3.5" /> Import into PostgreSQL
            </button>
          </div>

          {impPreview && (
            <div className="rounded-2xl border border-hairline bg-card/70 p-3 text-xs space-y-1">
              <div>
                <strong>{impPreview.dry_run === true ? "Preview" : "Imported"}</strong>: {String(impPreview.total_candidate_rows)} rows · New: {String(impPreview.new_rows)} · Duplicates: {String(impPreview.duplicate_rows)}
              </div>
              <div className="text-muted-foreground">
                Range: {String((impPreview.date_range as Record<string, string>)?.start_utc)} to {String((impPreview.date_range as Record<string, string>)?.end_utc)}
              </div>
            </div>
          )}

          {blockedArchives.length > 0 && (
            <div className="border-t border-hairline pt-2 text-[11px] text-muted-foreground">
              Gated external archives (require manual user download/license portal): {blockedArchives.map((b) => `${b.dataset_name} (${b.status})`).join(", ")}.
            </div>
          )}
        </div>
      </div>

      <div className="grid gap-5 lg:grid-cols-2">
        <div className="glass-panel rounded-3xl p-5 space-y-4">
          <div className="flex items-center gap-2">
            <Gauge className="size-4 text-glow" />
            <h3 className="text-sm font-semibold">CSV Reading Upload ({selectedBuilding?.building_id || "none"})</h3>
          </div>
          <textarea
            aria-label="CSV energy upload"
            rows={5}
            value={csvText}
            onChange={(e) => setCsvText(e.target.value)}
            className="w-full rounded-xl border border-hairline bg-background p-3 font-mono text-xs"
          />
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
            <label className="inline-flex items-center gap-2">
              <input type="checkbox" checked={csvIsTest} onChange={(e) => setCsvIsTest(e.target.checked)} />
              <span>Label uploaded rows as `test_data` (uncheck for `historical_data`)</span>
            </label>
            <button
              type="button"
              disabled={!selectedBuilding}
              onClick={async () => {
                if (!selectedBuilding) return;
                setErr(null);
                try {
                  const res = await api.uploadCsv(token, selectedBuilding.building_id, csvText, csvIsTest);
                  setFeedback(`Uploaded ${res.inserted} inserted, ${res.updated} revised, ${res.duplicates} duplicate rows (${res.provenance_class}).`);
                  await onRefreshAll();
                } catch (e) {
                  setErr((e as Error).message);
                }
              }}
              className="rounded-xl bg-glow px-4 py-2 font-semibold text-black disabled:opacity-40"
            >
              Upload CSV
            </button>
          </div>
        </div>

        <div className="glass-panel rounded-3xl p-5 space-y-4">
          <div className="flex items-center gap-2">
            <Radio className="size-4 text-glow" />
            <h3 className="text-sm font-semibold">Meters & Gateway Reachability</h3>
          </div>
          <div className="flex flex-wrap gap-2 text-xs">
            <input placeholder="Meter ID" value={meterId} onChange={(e) => setMeterId(e.target.value)} className="rounded-xl border border-hairline bg-background px-3 py-2" />
            <input type="number" min="1" value={meterInterval} onChange={(e) => setMeterInterval(Number(e.target.value))} className="w-28 rounded-xl border border-hairline bg-background px-3 py-2" />
            <button
              type="button"
              disabled={!selectedBuilding || !meterId.trim()}
              onClick={async () => {
                if (!selectedBuilding) return;
                setErr(null);
                try {
                  await api.registerMeter(token, {
                    meter_id: meterId.trim(),
                    building_id: selectedBuilding.building_id,
                    meter_name: meterId.trim(),
                    sampling_interval_seconds: meterInterval,
                    unit: "kwh",
                  });
                  setMeterId("");
                  setFeedback("Meter registered cleanly.");
                  await onRefreshAll();
                } catch (e) {
                  setErr((e as Error).message);
                }
              }}
              className="rounded-xl border border-hairline px-3 py-2 hover:border-glow/40 disabled:opacity-40"
            >
              Add Meter ({meters.length})
            </button>
          </div>

          <div className="border-t border-hairline pt-3 space-y-2 text-xs">
            <div className="font-medium text-foreground">Test Live Hardware Gateway (Modbus-TCP / MQTT / HTTP)</div>
            <div className="flex flex-wrap gap-2">
              <select value={gwProto} onChange={(e) => setGwProto(e.target.value as "modbus_tcp" | "mqtt_tcp" | "http_json")} className="rounded-xl border border-hairline bg-background px-2.5 py-2">
                <option value="modbus_tcp">Modbus-TCP</option>
                <option value="mqtt_tcp">MQTT Broker TCP</option>
                <option value="http_json">HTTP/JSON Endpoint</option>
              </select>
              <input value={gwEndpoint} onChange={(e) => setGwEndpoint(e.target.value)} className="flex-1 min-w-[160px] rounded-xl border border-hairline bg-background px-3 py-2 font-mono" />
              <button
                type="button"
                onClick={async () => {
                  setErr(null);
                  try {
                    setGwResult(await api.probeGateway(token, { protocol: gwProto, endpoint: gwEndpoint }));
                  } catch (e) {
                    setErr((e as Error).message);
                  }
                }}
                className="rounded-xl border border-hairline px-3 py-2 hover:border-glow/40"
              >
                Probe Endpoint
              </button>
            </div>
            {gwResult && (
              <p className={gwResult.reachable === true ? "text-glow" : "text-amber"}>
                [{String(gwResult.status)}] {String(gwResult.detail)}
              </p>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
