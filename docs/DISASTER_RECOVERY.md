# ENERGIX AI — Staging Disaster Recovery Runbook

## 1. Automated Non-Destructive Backup & Isolated Restore Check

Run `scripts/backup_restore.ps1` from repository root:

```powershell
# Backup only -> writes runtime/backups/energix_staging_<timestamp>.sql
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\backup_restore.ps1 -Action backup

# Full Backup + Isolated Restore Verification (never touches primary DB)
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\backup_restore.ps1 -Action verify-restore
```

Verified execution (`2026-12-17`):
- Logical SQL dump size: `160,806` bytes.
- Restored into temporary isolated database `energix_restore_verify_20261217_231434`.
- Verified Alembic version & row counts: `0004_v4_workflows_reports|14|9|224|1|6`.
- Temporary verification database dropped cleanly afterward.

## 2. Full Production / Staging Recovery Procedure
1. Stop backend service first (`docker compose --env-file .env.staging -f docker-compose.staging.yml stop backend`) so no writes hit DB mid-restore.
2. Restore target database (`psql` from `runtime/backups/energix_staging_<ts>.sql`).
3. Verify schema revision matches code (`docker compose ... exec backend alembic current`).
4. Verify persisted volumes (`energix_staging_personalized`, `energix_staging_runtime`) and dataset/model SHA-256 digests (`model/artifacts/reproducibility.json`, `nilm/artifacts/nilm_manifest.json`).
5. Start backend (`docker compose ... up -d --wait backend`) and check `GET /api/v1/health/db`.
