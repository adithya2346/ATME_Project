# GPS Location & Live Weather Intelligence — Setup & Operations Guide

## 1. Local Windows PowerShell Setup

1. Ensure PostgreSQL 16 (`docker compose up -d`), Python 3.11 `.venv` (`model\.venv`), and `frontend/node_modules` are installed per [README.md](file:///c:/Users/deeks/Downloads/ATME_Project/README.md).
2. Optional Google Reverse Geocoding configuration (leave empty to run GPS coordinates + Open-Meteo without Google reverse-geocoded street-level lookup):
   ```powershell
   $env:GOOGLE_GEOCODING_API_KEY = "your-server-side-restricted-google-key"
   $env:ENERGIX_GEOCODE_RATE_LIMIT_PER_MIN = "30"
   ```
   Never prefix this key with `VITE_` or `NEXT_PUBLIC_`.
3. Launch FastAPI (`127.0.0.1:8000`) and React Vite (`127.0.0.1:5173`):
   ```powershell
   .\start_app.ps1
   ```
   Or manually in two shells:
   ```powershell
   .\model\.venv\Scripts\python.exe -m uvicorn api.main:app --host 127.0.0.1 --port 8000
   cd frontend ; npm run dev -- --host 127.0.0.1 --port 5173
   ```

## 2. Google Cloud Console Hardening Steps (External Setup Checklist)
These steps must be configured by the cloud owner in Google Cloud Console before production use:
1. Create or select a dedicated Google Cloud project and attach billing if required.
2. Enable **Geocoding API**.
3. Create a dedicated API key and restrict **API restrictions** exclusively to **Geocoding API**.
4. Apply **Application restrictions → IP addresses** matching your deployed FastAPI egress IPs (not HTTP referrer restrictions, since requests originate server-side).
5. Configure per-minute / per-day API quota caps in Google Cloud Console and enable billing budget alerts *(note: billing budget alerts send notifications and do **not** automatically enforce a hard spending cap unless quota limits or billing automation are set)*.
6. Store `GOOGLE_GEOCODING_API_KEY` only in server environment secrets and rotate immediately if exposure is suspected.

## 3. Open-Meteo Configuration Notes
- Keyless endpoint (`https://api.open-meteo.com/v1/forecast`); requires no server secret.
- Data is model-based weather output licensed under **CC BY 4.0**; keep visible `"Weather data by Open-Meteo.com"` attribution active.
- Review Open-Meteo pricing/subscription plans before commercial or high-concurrency deployment.

## 4. Running Automated Tests Locally
```powershell
.\model\.venv\Scripts\python.exe -m pytest -v
cd frontend ; npm run lint ; npm run test -- --run ; cmd /c npm run build
```

## 5. Troubleshooting
- **`Location access is disabled.`:** Grant location permission in browser site settings for `https://...` or `http://127.0.0.1:5173` / `http://localhost:5173`, or use **Choose Location Manually**.
- **`HTTPS required for browser location`:** Non-localhost HTTP origins disable `navigator.geolocation`; deploy behind HTTPS in production.
- **`Location detected, address unavailable.`:** `GOOGLE_GEOCODING_API_KEY` is unset (`503`) or upstream returned `ZERO_RESULTS`/`REQUEST_DENIED`; weather lookup continues automatically if consent & coordinates remain valid.
