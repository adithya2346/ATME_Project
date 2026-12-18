export type ApplianceCategory = "basic" | "luxury";

export type RoomId =
  | "kitchen"
  | "drawing-room"
  | "bedroom"
  | "study-room"
  | "bathroom"
  | "balcony-utility"
  | "main-entrance";

export interface RoomDefinition {
  id: RoomId;
  label: string;
}

export type ApplianceIconKey =
  | "refrigerator"
  | "cup-soda"
  | "droplets"
  | "cooking-pot"
  | "flame"
  | "coffee"
  | "utensils"
  | "tv"
  | "fan"
  | "wifi"
  | "radio"
  | "lamp"
  | "alarm-clock"
  | "smartphone"
  | "flashlight"
  | "laptop"
  | "monitor"
  | "printer"
  | "battery-charging"
  | "headphones"
  | "shower-head"
  | "wind"
  | "washing-machine"
  | "waves"
  | "bell-ring"
  | "battery"
  | "plug"
  | "shield-check"
  | "sparkles"
  | "microwave"
  | "volume-2"
  | "speaker"
  | "gamepad-2"
  | "projector"
  | "home"
  | "air-vent"
  | "blinds"
  | "scan-face"
  | "sliders"
  | "box"
  | "hard-drive"
  | "video"
  | "key-round";

export interface CatalogueAppliance {
  readonly id: string;
  readonly name: string;
  readonly category: ApplianceCategory;
  readonly defaultRoomId: RoomId;
  readonly iconKey: ApplianceIconKey;
  readonly referencePowerW: number;
}

export type ApplianceReadinessState =
  | "selected"
  | "not_connected"
  | "connected"
  | "telemetry_available"
  | "automation_supported";

export interface ApplianceMonitoringReadinessFields {
  deviceId?: null;
  connectionStatus?: "not_connected" | null;
  lastCommunicationAt?: null;
  powerWatts?: null;
  cumulativeKwh?: null;
  telemetryAvailable?: null;
  automationSupported?: null;
}

export interface MyApplianceInventoryItem extends ApplianceMonitoringReadinessFields {
  catalogueId: string;
  displayName?: string;
  limitW?: number;
  quantity: number;
  roomId: RoomId;
  ratedPowerW?: number;
  dailyUsageHours?: number;
}

export interface MyAppliancesStoragePayload {
  version: 1;
  savedAt: string;
  items: MyApplianceInventoryItem[];
}

export interface ApplianceFieldErrors {
  quantity?: string;
  roomId?: string;
  ratedPowerW?: string;
  dailyUsageHours?: string;
}

export interface ApplianceDraftInput {
  quantityText: string;
  roomId: RoomId;
  ratedPowerText: string;
  dailyUsageHoursText: string;
}

export interface InventoryEstimationSummary {
  selectedTypesCount: number;
  totalQuantity: number;
  basicSelectedCount: number;
  luxurySelectedCount: number;
  includedInEstimateCount: number;
  excludedMissingInputsCount: number;
  totalEstimatedDailyKwh: number;
  totalEstimatedMonthlyKwh: number;
  totalEstimatedAnnualKwh: number;
}
