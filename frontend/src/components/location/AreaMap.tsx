import { useEffect, useRef, useState } from "react";
import { LocateFixed, Map as MapIcon } from "lucide-react";
import { roundCoordinate2 } from "../../lib/weatherService";
import type { Map as LeafletMap } from "leaflet";

function TileMap({ lat, lng }: { lat: number; lng: number }) {
  const host = useRef<HTMLDivElement>(null);
  const mapRef = useRef<LeafletMap | null>(null);
  const [status, setStatus] = useState<"loading" | "ready" | "error">(
    "loading",
  );
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let disposed = false;
    let observer: ResizeObserver | undefined;
    const timeout = window.setTimeout(() => setStatus("error"), 12000);
    setStatus("loading");
    async function mount() {
      const { default: L } = await import("./leaflet");
      if (disposed || !host.current) return;
      const map = L.map(host.current, {
        scrollWheelZoom: false,
        zoomAnimation: false,
        fadeAnimation: false,
        minZoom: 3,
        maxZoom: 16,
      }).setView([lat, lng], 12);
      mapRef.current = map;
      map.attributionControl.setPrefix(false);
      const tiles = L.tileLayer(
        "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
        {
          attribution:
            '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap contributors</a>',
          updateWhenIdle: true,
          keepBuffer: 1,
          referrerPolicy: "strict-origin-when-cross-origin",
        },
      );
      let failed = false;
      tiles.on("loading", () => {
        failed = false;
      });
      tiles.on("tileerror", () => {
        failed = true;
      });
      tiles.on("load", () => {
        window.clearTimeout(timeout);
        if (!disposed) setStatus(failed ? "error" : "ready");
      });
      tiles.addTo(map);
      L.circleMarker([lat, lng], {
        radius: 21,
        color: "#00e88f",
        weight: 1,
        fillOpacity: 0.22,
        interactive: false,
      }).addTo(map);
      L.circleMarker([lat, lng], {
        radius: 7,
        color: "#07110f",
        weight: 3,
        fillColor: "#00e88f",
        fillOpacity: 1,
        interactive: false,
      }).addTo(map);
      if (typeof ResizeObserver !== "undefined") {
        observer = new ResizeObserver(() =>
          map.invalidateSize({ animate: false }),
        );
        observer.observe(host.current);
      }
    }
    void mount().catch(() => {
      if (!disposed) setStatus("error");
    });
    return () => {
      disposed = true;
      window.clearTimeout(timeout);
      observer?.disconnect();
      mapRef.current?.remove();
      mapRef.current = null;
    };
  }, [lat, lng, attempt]);
  return (
    <div className="area-map">
      <div
        ref={host}
        className="map-host"
        role="region"
        aria-label="Approximate location map. Use arrow keys to pan and plus or minus to zoom."
      />
      <button
        className="recenter"
        aria-label="Recenter map"
        onClick={() =>
          mapRef.current?.setView([lat, lng], 12, { animate: false })
        }
      >
        <LocateFixed size={18} />
      </button>
      {status !== "ready" && (
        <div className="map-info" role="status">
          {status === "loading" ? (
            "Loading area map…"
          ) : (
            <>
              Map tiles unavailable.{" "}
              <button onClick={() => setAttempt((n) => n + 1)}>
                Retry map
              </button>
            </>
          )}
        </div>
      )}
    </div>
  );
}

export function AreaMap({
  latitude,
  longitude,
}: {
  latitude: number;
  longitude: number;
}) {
  const [open, setOpen] = useState(false);
  const lat = roundCoordinate2(latitude),
    lng = roundCoordinate2(longitude);
  const supported = Math.abs(lat) <= 85.05;
  return (
    <>
      <div className="wx-area">
        <span>
          Latitude <b>{lat.toFixed(2)}°</b> · Longitude <b>{lng.toFixed(2)}°</b>
        </span>
        {supported ? (
          <button
            className="wx-link"
            aria-expanded={open}
            onClick={() => setOpen((v) => !v)}
          >
            <MapIcon size={16} />
            {open ? "Hide map" : "Show map"}
          </button>
        ) : (
          <span>Outside map coverage</span>
        )}
      </div>
      {open && supported && <TileMap lat={lat} lng={lng} />}
    </>
  );
}
