import React from "react";
import {
  AlertTriangle,
  BarChart3,
  Building2,
  Compass,
  Cpu,
  Database,
  Factory,
  FileText,
  Gauge,
  Home,
  LayoutDashboard,
  Radio,
  Settings,
  Zap,
} from "lucide-react";

export type PageKey =
  | "overview"
  | "energy-intelligence"
  | "consumption"
  | "forecasting"
  | "optimization"
  | "appliances"
  | "myAppliances"
  | "anomalies"
  | "industrial"
  | "buildings"
  | "replay"
  | "virtual-smart-meter"
  | "reports"
  | "models"
  | "settings";

export interface NavItem {
  key: PageKey;
  label: string;
  title: string;
  icon: React.ReactNode;
}

export const NAV_GROUPS: Array<{ group: string; items: NavItem[] }> = [
  {
    group: "Energy",
    items: [
      { key: "overview", label: "Overview", title: "Facility Overview & Weather", icon: <LayoutDashboard className="size-3.5" aria-hidden="true" /> },
      { key: "consumption", label: "Consumption", title: "Consumption Analysis", icon: <BarChart3 className="size-3.5" aria-hidden="true" /> },
      { key: "reports", label: "Reports", title: "Reports & Operational Pack", icon: <FileText className="size-3.5" aria-hidden="true" /> },
    ],
  },
  {
    group: "Intelligence",
    items: [
      { key: "energy-intelligence", label: "AI Energy Intelligence", title: "AI Energy Intelligence Dashboard", icon: <Compass className="size-3.5" aria-hidden="true" /> },
      { key: "forecasting", label: "Forecasting", title: "24-Hour Day-Ahead Forecasting", icon: <BarChart3 className="size-3.5" aria-hidden="true" /> },
      { key: "optimization", label: "Savings", title: "Tariff-Aware Optimization Savings", icon: <Zap className="size-3.5" aria-hidden="true" /> },
      { key: "anomalies", label: "Anomalies", title: "Anomaly Detection & Investigation", icon: <AlertTriangle className="size-3.5" aria-hidden="true" /> },
      { key: "appliances", label: "Circuit NILM", title: "Estimated Circuit Loads from Meter Data (NILM)", icon: <Cpu className="size-3.5" aria-hidden="true" /> },
      { key: "myAppliances", label: "My Appliances", title: "My Own Household Appliance Inventory", icon: <Home className="size-3.5" aria-hidden="true" /> },
      { key: "industrial", label: "Industrial", title: "Industrial Shift & Load Analytics", icon: <Factory className="size-3.5" aria-hidden="true" /> },
    ],
  },
  {
    group: "Operations",
    items: [
      { key: "virtual-smart-meter", label: "Virtual Smart Meter", title: "Virtual Smart Meter Appliance Simulator", icon: <Gauge className="size-3.5" aria-hidden="true" /> },
      { key: "buildings", label: "Buildings & Import", title: "Buildings, Meters & Historical Import", icon: <Building2 className="size-3.5" aria-hidden="true" /> },
      { key: "replay", label: "Live & Replay", title: "Live Telemetry & Simulation Replay", icon: <Radio className="size-3.5" aria-hidden="true" /> },
    ],
  },
  {
    group: "Admin",
    items: [
      { key: "models", label: "Models & Data", title: "Model Registry, Benchmarks & Datasets", icon: <Database className="size-3.5" aria-hidden="true" /> },
      { key: "settings", label: "Settings", title: "Tariff, Carbon & Organization Settings", icon: <Settings className="size-3.5" aria-hidden="true" /> },
    ],
  },
];

export const ALL_NAV = NAV_GROUPS.flatMap((g) => g.items);

export const VALID_PAGE_KEYS = new Set<PageKey>(ALL_NAV.map((i) => i.key));
