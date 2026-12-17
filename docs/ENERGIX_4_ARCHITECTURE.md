# ENERGIX 4.0 architecture constraints

Status: IN_PROGRESS; existing architecture is retained.

React consumes the existing FastAPI APIs. PostgreSQL remains the operational source of truth. Existing universal forecasting, industrial forecasting, historical benchmark artifacts and grouped-circuit NILM must remain intact.

Extend the current modules rather than introducing duplicate preprocessing or endpoint families. Historical research imports must remain explicit, timestamp-preserving and separate from private customer data and live telemetry. Model candidates require chronological validation before promotion. No individual appliance claims without suitable labelled data and independent evaluation.

Implementation decisions and their verification will be recorded as the corresponding phases execute. No new architecture is claimed implemented by this document.
