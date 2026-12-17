import { useCallback, useEffect, useRef, useState } from "react";
import {
  AnomalyItem,
  ApiError,
  ForecastResponse,
  ReadingPoint,
  RecommendationResponse,
  V1Building,
  api,
} from "../lib/api";
import { isAbortError } from "../lib/apiCore";

function isUnauthorizedReason(reason: unknown): boolean {
  return reason instanceof ApiError && reason.status === 401;
}

function isExpectedEmpty404(reason: unknown): boolean {
  return reason instanceof ApiError && reason.status === 404;
}

export function useWorkspaceData({
  token,
  selectedBid,
  onSelectDefaultBuilding,
  onSessionExpired,
}: {
  token: string | null;
  selectedBid: string;
  onSelectDefaultBuilding: (bid: string) => void;
  onSessionExpired: () => void;
}) {
  const [dbStatus, setDbStatus] = useState("checking");
  const [globalError, setGlobalError] = useState<string | null>(null);
  const [partialWarnings, setPartialWarnings] = useState<string[]>([]);
  const [buildingWarnings, setBuildingWarnings] = useState<string[]>([]);

  const [buildings, setBuildings] = useState<V1Building[]>([]);
  const [meters, setMeters] = useState<Array<Record<string, unknown>>>([]);
  const [datasets, setDatasets] = useState<Array<Record<string, unknown>>>([]);
  const [models, setModels] = useState<Array<Record<string, unknown>>>([]);
  const [tariffs, setTariffs] = useState<Array<Record<string, unknown>>>([]);
  const [histMetrics, setHistMetrics] = useState<{ mape: number; baseline_mape: number } | null>(null);

  const [loadingBuilding, setLoadingBuilding] = useState(false);
  const [readings, setReadings] = useState<ReadingPoint[]>([]);
  const [forecast, setForecast] = useState<ForecastResponse | null>(null);
  const [forecastMsg, setForecastMsg] = useState<string | null>(null);
  const [loadingForecast, setLoadingForecast] = useState(false);
  const [personalization, setPersonalization] = useState<Record<string, unknown> | null>(null);
  const [industrial, setIndustrial] = useState<Record<string, unknown> | null>(null);
  const [anomalies, setAnomalies] = useState<AnomalyItem[]>([]);
  const [recs, setRecs] = useState<RecommendationResponse | null>(null);
  const [nilmEligibility, setNilmEligibility] = useState<Record<string, unknown> | null>(null);
  const [nilmLatest, setNilmLatest] = useState<Record<string, unknown> | null>(null);
  const [nilmMetrics, setNilmMetrics] = useState<Record<string, unknown> | null>(null);
  const [appliances, setAppliances] = useState<Array<Record<string, unknown>>>([]);

  const orgAbortRef = useRef<AbortController | null>(null);
  const buildingAbortRef = useRef<AbortController | null>(null);
  const buildingReqSeq = useRef(0);
  const orgReqSeq = useRef(0);
  const mountedRef = useRef(true);
  const selectedBidRef = useRef(selectedBid);
  selectedBidRef.current = selectedBid;
  const onSelectDefaultBuildingRef = useRef(onSelectDefaultBuilding);
  onSelectDefaultBuildingRef.current = onSelectDefaultBuilding;

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      orgAbortRef.current?.abort();
      buildingAbortRef.current?.abort();
    };
  }, []);

  const checkHealth = useCallback(async () => {
    try {
      const h = (await api.dbHealth()) as {
        database: string;
        status: string;
        buildings: number;
        readings: number;
        scheduler_running?: boolean;
        degraded?: boolean;
        detail?: string | null;
      };
      if (!mountedRef.current) return;
      const schedSuffix = h.scheduler_running === false ? " · scheduler off" : "";
      setDbStatus(`${h.database}: ${h.status} (${h.buildings} buildings, ${h.readings} readings${schedSuffix})`);
      if (h.status === "degraded" || h.degraded) {
        setGlobalError(h.detail || "PostgreSQL/scheduler running in degraded mode.");
      } else {
        setGlobalError(null);
      }
    } catch (e) {
      if (!mountedRef.current || isAbortError(e)) return;
      setDbStatus("disconnected");
      setGlobalError((e as Error).message);
    }
    api
      .historicalMetrics()
      .then((m) => {
        if (mountedRef.current) setHistMetrics(m);
      })
      .catch(() => {
        if (mountedRef.current) setHistMetrics(null);
      });
  }, []);

  useEffect(() => {
    void checkHealth();
  }, [checkHealth]);

  const refreshOrgLists = useCallback(async () => {
    if (!token) return;
    orgAbortRef.current?.abort();
    const ac = new AbortController();
    orgAbortRef.current = ac;
    const reqId = ++orgReqSeq.current;

    const results = await Promise.allSettled([
      api.listBuildings(token, ac.signal),
      api.listMeters(token, undefined, ac.signal),
      api.getDatasets(token, ac.signal),
      api.getModels(token, ac.signal),
      api.getTariffs(token, ac.signal),
    ]);
    if (!mountedRef.current || ac.signal.aborted || orgReqSeq.current !== reqId) return;

    const rejected = results.filter((r): r is PromiseRejectedResult => r.status === "rejected");
    if (rejected.some((r) => isUnauthorizedReason(r.reason))) {
      onSessionExpired();
      return;
    }

    const [bRes, mRes, dRes, modRes, tRes] = results;
    const warnings: string[] = [];

    if (bRes.status === "fulfilled") {
      setBuildings(bRes.value.buildings);
      if (bRes.value.buildings.length > 0 && !bRes.value.buildings.some((b) => b.building_id === selectedBidRef.current)) {
        onSelectDefaultBuildingRef.current(bRes.value.buildings[0].building_id);
      }
      setGlobalError(null);
    } else {
      setGlobalError((bRes.reason as Error)?.message || "Unable to load organization buildings.");
    }

    if (mRes.status === "fulfilled") setMeters(mRes.value.meters);
    else warnings.push(`Meters unavailable (${(mRes.reason as Error)?.message || "error"})`);

    if (dRes.status === "fulfilled") setDatasets(dRes.value.datasets);
    else warnings.push(`Datasets unavailable (${(dRes.reason as Error)?.message || "error"})`);

    if (modRes.status === "fulfilled") setModels(modRes.value.models);
    else warnings.push(`Models unavailable (${(modRes.reason as Error)?.message || "error"})`);

    if (tRes.status === "fulfilled") setTariffs(tRes.value.tariffs);
    else warnings.push(`Tariffs unavailable (${(tRes.reason as Error)?.message || "error"})`);

    setPartialWarnings(warnings);
  }, [token, onSessionExpired]);

  const refreshSelectedBuilding = useCallback(async () => {
    if (!token || !selectedBid) return;
    buildingAbortRef.current?.abort();
    const ac = new AbortController();
    buildingAbortRef.current = ac;
    const reqId = ++buildingReqSeq.current;

    setLoadingBuilding(true);
    setBuildingWarnings([]);
    setReadings([]);
    setForecast(null);
    setForecastMsg(null);
    setPersonalization(null);
    setIndustrial(null);
    setAnomalies([]);
    setRecs(null);
    setNilmEligibility(null);
    setNilmLatest(null);
    setAppliances([]);

    const settled = await Promise.allSettled([
      api.getReadings(token, selectedBid, 168, ac.signal),
      api.latestForecast(token, selectedBid, ac.signal),
      api.personalizationStatus(token, selectedBid, ac.signal),
      api.industrialAnalytics(token, selectedBid, ac.signal),
      api.getAnomalies(token, selectedBid, undefined, ac.signal),
      api.getRecommendations(token, selectedBid, undefined, ac.signal),
      api.nilmEligibility(token, selectedBid, ac.signal),
      api.nilmLatest(token, selectedBid, ac.signal),
      api.nilmMetrics(token, ac.signal),
      api.listAppliances(token, selectedBid, ac.signal),
    ]);
    if (!mountedRef.current || ac.signal.aborted || buildingReqSeq.current !== reqId) return;

    if (settled.some((r) => r.status === "rejected" && isUnauthorizedReason(r.reason))) {
      setLoadingBuilding(false);
      onSessionExpired();
      return;
    }

    const [rRes, fcRes, pRes, iRes, aRes, recRes, nElig, nLat, nMet, appRes] = settled;
    const bWarnings: string[] = [];

    if (rRes.status === "fulfilled") setReadings(rRes.value.readings);
    else {
      setReadings([]);
      bWarnings.push(`Readings failed to load (${(rRes.reason as Error)?.message || "error"})`);
    }

    if (fcRes.status === "fulfilled") {
      setForecast(fcRes.value);
      setForecastMsg(null);
    } else {
      setForecast(null);
      const fcMsg = (fcRes.reason as Error)?.message || "No forecast generated yet.";
      setForecastMsg(fcMsg);
      if (!isExpectedEmpty404(fcRes.reason) && !/no forecast/i.test(fcMsg)) {
        bWarnings.push(`Latest forecast failed to load (${fcMsg})`);
      }
    }

    if (pRes.status === "fulfilled") setPersonalization(pRes.value);
    else {
      setPersonalization(null);
      bWarnings.push(`Personalization failed to load (${(pRes.reason as Error)?.message || "error"})`);
    }

    if (iRes.status === "fulfilled") setIndustrial(iRes.value);
    else {
      setIndustrial(null);
      bWarnings.push(`Industrial analytics failed to load (${(iRes.reason as Error)?.message || "error"})`);
    }

    if (aRes.status === "fulfilled") setAnomalies(aRes.value.anomalies);
    else {
      setAnomalies([]);
      bWarnings.push(`Anomalies failed to load (${(aRes.reason as Error)?.message || "error"})`);
    }

    if (recRes.status === "fulfilled") setRecs(recRes.value);
    else {
      setRecs(null);
      bWarnings.push(`Recommendations failed to load (${(recRes.reason as Error)?.message || "error"})`);
    }

    if (nElig.status === "fulfilled") setNilmEligibility(nElig.value);
    else {
      setNilmEligibility(null);
      bWarnings.push(`NILM eligibility failed to load (${(nElig.reason as Error)?.message || "error"})`);
    }

    if (nLat.status === "fulfilled") setNilmLatest(nLat.value);
    else {
      setNilmLatest(null);
      const nMsg = (nLat.reason as Error)?.message || "No NILM runs found.";
      if (!isExpectedEmpty404(nLat.reason) && !/no nilm/i.test(nMsg)) {
        bWarnings.push(`NILM run failed to load (${nMsg})`);
      }
    }

    if (nMet.status === "fulfilled") setNilmMetrics(nMet.value);
    else {
      setNilmMetrics(null);
      bWarnings.push(`NILM metrics failed to load (${(nMet.reason as Error)?.message || "error"})`);
    }

    if (appRes.status === "fulfilled") setAppliances(appRes.value.appliances);
    else {
      setAppliances([]);
      bWarnings.push(`Appliances failed to load (${(appRes.reason as Error)?.message || "error"})`);
    }

    setBuildingWarnings(bWarnings);
    setLoadingBuilding(false);
  }, [token, selectedBid, onSessionExpired]);

  useEffect(() => {
    if (token) void refreshOrgLists();
  }, [token, refreshOrgLists]);

  useEffect(() => {
    if (token && selectedBid) void refreshSelectedBuilding();
  }, [token, selectedBid, refreshSelectedBuilding]);

  const runForecast = useCallback(
    async (options: { mode?: "live" | "historical" | "replay"; model_family?: "auto" | "lightgbm" | "xgboost" } = {}) => {
      if (!token || !selectedBid) return;
      setLoadingForecast(true);
      setForecastMsg(null);
      try {
        const res = await api.generateForecast(token, selectedBid, options);
        if (mountedRef.current) setForecast(res);
      } catch (e) {
        if (isUnauthorizedReason(e)) {
          onSessionExpired();
          return;
        }
        if (mountedRef.current) setForecastMsg((e as Error).message);
      } finally {
        if (mountedRef.current) setLoadingForecast(false);
      }
    },
    [token, selectedBid, onSessionExpired]
  );

  const retryAll = useCallback(async () => {
    await checkHealth();
    await refreshOrgLists();
    await refreshSelectedBuilding();
  }, [checkHealth, refreshOrgLists, refreshSelectedBuilding]);

  return {
    dbStatus,
    globalError,
    partialWarnings,
    buildingWarnings,
    buildings,
    setBuildings,
    meters,
    datasets,
    models,
    tariffs,
    histMetrics,
    loadingBuilding,
    readings,
    forecast,
    forecastMsg,
    loadingForecast,
    personalization,
    industrial,
    anomalies,
    recs,
    nilmEligibility,
    nilmLatest,
    nilmMetrics,
    appliances,
    refreshOrgLists,
    refreshSelectedBuilding,
    runForecast,
    retryAll,
  };
}
