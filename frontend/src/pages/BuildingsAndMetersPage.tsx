import { useEffect, useState } from "react";
import { Building2, CheckCircle2, Database, Gauge, Radio } from "lucide-react";
import { HistoricalCatalogDataset, V1Building, api } from "../lib/api";
import { EmptyState, PageHeader } from "../components/ui/Primitives";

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
      <PageHeader
        eyebrow="OPERATIONS & INGESTION"
        title="Buildings, Meters & Historical Import"
        subtitle="Manage organization facilities, registered meters, BDG2/UCI historical datasets, CSV uploads, and live hardware gateway probes."
      />

      {(feedback || err) && (
        <div
          role={err ? "alert" : "status"}
          className={`rounded-xl border px-4 py-3 text-xs ${
            err ? "border-destructive/40 bg-destructive/10 text-destructive" : "border-glow/40 bg-glow/10 text-glow"
          }`}
        >
          {err || feedback}
        </div>
      )}

      <div className="grid gap-5 lg:grid-cols-2">
        <section aria-label="Organization Buildings" className="glass-panel rounded-2xl p-5 space-y-4">
          <div className="flex items-center gap-2">
            <Building2 className="size-4 text-glow" aria-hidden="true" />
            <h2 className="text-base font-semibold">Organization Buildings ({buildings.length})</h2>
          </div>

          {buildings.length === 0 ? (
            <EmptyState
              title="No buildings registered yet"
              description="Register your first facility below or import a benchmark facility on the right."
            />
          ) : (
            <div className="max-h-56 overflow-y-auto space-y-2">
              {buildings.map((b) => (
                <div
                  key={b.building_id}
                  className={`flex items-center justify-between gap-2 rounded-xl border p-3 text-xs ${
                    selectedBuilding?.building_id === b.building_id ? "border-glow/50 bg-glow/10" : "border-hairline bg-surface/50"
                  }`}
                >
                  <button type="button" onClick={() => onSelectBuilding(b.building_id)} className="min-h-[36px] text-left flex-1">
                    <div className="font-semibold text-foreground">{b.display_name}</div>
                    <div className="text-muted-foreground">
                      {b.building_id} · {b.building_category} · {b.timezone} · {b.history_hours}h · Level {b.forecasting_level}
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
                    className="min-h-[34px] rounded-lg border border-hairline px-2.5 py-1 hover:border-glow/40"
                  >
                    Auto-Classify
                  </button>
                </div>
              ))}
            </div>
          )}

          {classifyResult && (
            <div role="status" className="rounded-xl border border-hairline bg-surface/70 p-3 text-xs">
              <div>
                Classifier top prediction: <strong>{String(classifyResult.predicted_category)}</strong> (confidence{" "}
                {String(classifyResult.confidence)}).
              </div>
              {Boolean(classifyResult.requires_confirmation) && (
                <div className="text-signal mt-1">
                  Low confidence (&lt;0.55) triggered UNKNOWN abstention; verify building category manually.
                </div>
              )}
            </div>
          )}

          <form
            className="grid gap-2.5 border-t border-hairline pt-4 sm:grid-cols-2 text-xs"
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
            <label className="space-y-1">
              <span className="text-muted-foreground">Building ID</span>
              <input
                required
                placeholder="e.g. Hostel_North"
                value={newBldId}
                onChange={(e) => setNewBldId(e.target.value)}
                className="w-full rounded-xl border border-hairline bg-background px-3 py-2 text-xs"
              />
            </label>
            <label className="space-y-1">
              <span className="text-muted-foreground">Display Name</span>
              <input
                required
                placeholder="North Student Hostel"
                value={newBldName}
                onChange={(e) => setNewBldName(e.target.value)}
                className="w-full rounded-xl border border-hairline bg-background px-3 py-2 text-xs"
              />
            </label>
            <label className="space-y-1">
              <span className="text-muted-foreground">Building Category</span>
              <select
                value={newBldCat}
                onChange={(e) => setNewBldCat(e.target.value)}
                className="w-full rounded-xl border border-hairline bg-background px-3 py-2 text-xs"
              >
                <option>Residential</option>
                <option>Commercial</option>
                <option>Education</option>
                <option>Industrial</option>
                <option>Unknown</option>
              </select>
            </label>
            <label className="space-y-1">
              <span className="text-muted-foreground">Floor Area (m², optional)</span>
              <input
                placeholder="e.g. 140"
                type="number"
                min="1"
                value={newBldArea}
                onChange={(e) => setNewBldArea(e.target.value)}
                className="w-full rounded-xl border border-hairline bg-background px-3 py-2 text-xs"
              />
            </label>
            <label className="space-y-1">
              <span className="text-muted-foreground">Facility Timezone</span>
              <input
                placeholder="e.g. Asia/Kolkata"
                value={newBldTz}
                onChange={(e) => setNewBldTz(e.target.value)}
                className="w-full rounded-xl border border-hairline bg-background px-3 py-2 text-xs"
              />
            </label>
            <div className="flex items-end">
              <button
                type="submit"
                className="min-h-[38px] w-full rounded-xl bg-glow px-3 py-2 text-xs font-semibold text-black hover:opacity-90"
              >
                Register Building
              </button>
            </div>
          </form>
        </section>

        <section aria-label="Historical Dataset Importer" className="glass-panel rounded-2xl p-5 space-y-4">
          <div className="flex items-center gap-2">
            <Database className="size-4 text-glow" aria-hidden="true" />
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
              <select
                value={impSourceBld}
                onChange={(e) => setImpSourceBld(e.target.value)}
                className="w-full rounded-xl border border-hairline bg-background px-3 py-2"
              >
                {(activeDs?.facilities ?? []).map((f) => (
                  <option key={f.building_id} value={f.building_id}>
                    {f.building_id} ({f.category}, {f.observations}h)
                  </option>
                ))}
              </select>
            </label>
            <label className="space-y-1">
              <span>Custom Target ID (optional)</span>
              <input
                placeholder="Leave blank for source ID"
                value={impTargetBld}
                onChange={(e) => setImpTargetBld(e.target.value)}
                className="w-full rounded-xl border border-hairline bg-background px-3 py-2"
              />
            </label>
            <label className="space-y-1">
              <span>Hours Window (max 25,000)</span>
              <input
                type="number"
                min="24"
                max="25000"
                value={impHours}
                onChange={(e) => setImpHours(Number(e.target.value))}
                className="w-full rounded-xl border border-hairline bg-background px-3 py-2"
              />
            </label>
          </div>

          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              disabled={busy || !catalog.length}
              onClick={() => void runImport(true)}
              className="min-h-[38px] rounded-xl border border-hairline px-3.5 py-2 text-xs hover:bg-surface disabled:opacity-40"
            >
              Preview (Dry Run)
            </button>
            <button
              type="button"
              disabled={busy || !catalog.length}
              onClick={() => void runImport(false)}
              className="min-h-[38px] inline-flex items-center gap-1.5 rounded-xl bg-glow px-4 py-2 text-xs font-semibold text-black hover:opacity-90 disabled:opacity-40"
            >
              <CheckCircle2 className="size-3.5" aria-hidden="true" /> Import into PostgreSQL
            </button>
          </div>

          {impPreview && (
            <div className="rounded-xl border border-hairline bg-surface/70 p-3 text-xs space-y-1">
              <div>
                <strong>{impPreview.dry_run === true ? "Preview" : "Imported"}</strong>: {String(impPreview.total_candidate_rows)} rows · New:{" "}
                {String(impPreview.new_rows)} · Duplicates: {String(impPreview.duplicate_rows)}
              </div>
              <div className="text-muted-foreground">
                Range: {String((impPreview.date_range as Record<string, string>)?.start_utc)} to{" "}
                {String((impPreview.date_range as Record<string, string>)?.end_utc)}
              </div>
            </div>
          )}

          {blockedArchives.length > 0 && (
            <div className="border-t border-hairline pt-2 text-[11px] text-muted-foreground">
              Gated external archives (require manual user download/license portal):{" "}
              {blockedArchives.map((b) => `${b.dataset_name} (${b.status})`).join(", ")}.
            </div>
          )}
        </section>
      </div>

      <div className="grid gap-5 lg:grid-cols-2">
        <section aria-label="CSV Reading Upload" className="glass-panel rounded-2xl p-5 space-y-4">
          <div className="flex items-center gap-2">
            <Gauge className="size-4 text-glow" aria-hidden="true" />
            <h2 className="text-sm font-semibold">CSV Reading Upload ({selectedBuilding?.building_id || "none"})</h2>
          </div>
          <label className="block space-y-1 text-xs">
            <span className="text-muted-foreground">Hourly telemetry CSV rows (`timestamp,kwh,temperature_c`)</span>
            <textarea
              aria-label="CSV energy upload"
              rows={5}
              value={csvText}
              onChange={(e) => setCsvText(e.target.value)}
              className="w-full rounded-xl border border-hairline bg-background p-3 font-mono text-xs"
            />
          </label>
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
              className="min-h-[38px] rounded-xl bg-glow px-4 py-2 font-semibold text-black disabled:opacity-40"
            >
              Upload CSV
            </button>
          </div>
        </section>

        <section aria-label="Meters and Gateway Reachability" className="glass-panel rounded-2xl p-5 space-y-4">
          <div className="flex items-center gap-2">
            <Radio className="size-4 text-glow" aria-hidden="true" />
            <h2 className="text-sm font-semibold">Registered Meters ({meters.length}) &amp; Gateway Reachability</h2>
          </div>
          <div className="grid gap-2 sm:grid-cols-[1fr_7.5rem_auto] items-end text-xs">
            <label className="space-y-1">
              <span className="text-muted-foreground">Meter ID</span>
              <input
                placeholder="e.g. MAIN_MTR_01"
                value={meterId}
                onChange={(e) => setMeterId(e.target.value)}
                className="w-full rounded-xl border border-hairline bg-background px-3 py-2"
              />
            </label>
            <label className="space-y-1">
              <span className="text-muted-foreground">Interval (sec)</span>
              <input
                type="number"
                min="1"
                value={meterInterval}
                onChange={(e) => setMeterInterval(Number(e.target.value))}
                className="w-full rounded-xl border border-hairline bg-background px-3 py-2"
              />
            </label>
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
              className="min-h-[38px] rounded-xl border border-hairline px-3 py-2 hover:border-glow/40 disabled:opacity-40"
            >
              Add Meter
            </button>
          </div>

          {meters.length > 0 ? (
            <div className="max-h-40 overflow-auto rounded-xl border border-hairline bg-background p-2">
              <table className="w-full text-left text-xs">
                <caption className="sr-only">Registered organization meters</caption>
                <thead>
                  <tr className="border-b border-hairline text-muted-foreground">
                    <th scope="col" className="py-1.5 pr-3">Meter ID</th>
                    <th scope="col" className="py-1.5 pr-3">Building</th>
                    <th scope="col" className="py-1.5 pr-3">Interval</th>
                    <th scope="col" className="py-1.5">Unit / Method</th>
                  </tr>
                </thead>
                <tbody>
                  {meters.map((m, idx) => (
                    <tr key={`${String(m.meter_id ?? idx)}`} className="border-b border-hairline/40 font-mono text-[11px]">
                      <td className="py-1.5 pr-3 text-foreground">{String(m.meter_id ?? "—")}</td>
                      <td className="py-1.5 pr-3 text-muted-foreground">{String(m.building_id ?? "—")}</td>
                      <td className="py-1.5 pr-3">{String(m.sampling_interval_seconds ?? "—")}s</td>
                      <td className="py-1.5 text-muted-foreground">
                        {String(m.unit ?? "kwh")} · {String(m.ingestion_method ?? "api_json")}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="text-xs text-muted-foreground">No meters registered for this organization yet.</p>
          )}

          <div className="border-t border-hairline pt-3 space-y-2 text-xs">
            <div className="font-medium text-foreground">Test Live Hardware Gateway (Modbus-TCP / MQTT / HTTP)</div>
            <div className="grid gap-2 sm:grid-cols-[10rem_1fr_auto] items-end">
              <label className="space-y-1">
                <span className="text-muted-foreground">Protocol</span>
                <select
                  value={gwProto}
                  onChange={(e) => setGwProto(e.target.value as "modbus_tcp" | "mqtt_tcp" | "http_json")}
                  className="w-full rounded-xl border border-hairline bg-background px-2.5 py-2"
                >
                  <option value="modbus_tcp">Modbus-TCP</option>
                  <option value="mqtt_tcp">MQTT Broker TCP</option>
                  <option value="http_json">HTTP/JSON Endpoint</option>
                </select>
              </label>
              <label className="space-y-1">
                <span className="text-muted-foreground">Gateway Endpoint</span>
                <input
                  value={gwEndpoint}
                  onChange={(e) => setGwEndpoint(e.target.value)}
                  className="w-full rounded-xl border border-hairline bg-background px-3 py-2 font-mono"
                />
              </label>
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
                className="min-h-[38px] rounded-xl border border-hairline px-3 py-2 hover:border-glow/40"
              >
                Probe Endpoint
              </button>
            </div>
            {gwResult && (
              <p role="status" className={gwResult.reachable === true ? "text-glow" : "text-signal"}>
                [{String(gwResult.status)}] {String(gwResult.detail)}
              </p>
            )}
          </div>
        </section>
      </div>
    </div>
  );
}
