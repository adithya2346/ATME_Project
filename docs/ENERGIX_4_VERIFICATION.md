# ENERGIX 4.0 verification evidence

## Baseline commands

Shell commands were run through rtk per local instructions.

| Command | Observed result |
|---|---|
| git status --short | Only untracked AGENTS.md initially |
| git fetch origin --prune | Exit 0 |
| git diff --check | Exit 0 |
| git switch -c feat/energix-4-user-experience-intelligence origin/main | Exit 0 |
| gh pr list --state all --limit 10 --json number,state,title,url | PRs 1–7 MERGED |
| pytest -q (global interpreter) | Collection failed; Python 3.14 lacks project dependencies |
| npm run build (initial attempt) | Windows OS error 1455, insufficient paging file |
| cmd /c npm run build (retry) | Exit 0; TypeScript and Vite succeeded; 2207 modules; JS 727.35 kB / gzip 212.29 kB |
| model/.venv/Scripts/python.exe -m pytest -v | Exit 0; 189 passed, 0 failed, 0 skipped, 1 warning (40.88s) |
| cd frontend ; npm run test | Exit 0; 3 test files, 7 tests passed |
| cd frontend ; npm run lint | Exit 0; 0 ESLint errors |
| 5 legacy Member 1 SHA-256 checksums | Verified matching raw CRLF (data/*) and Git LF (model/artifacts/*.txt) per .github/workflows/ci.yml |
| uv pip install xgboost==3.2.0 | Exit 0; xgboost 3.2.0, lightgbm 4.6.0, sklearn 1.9.1 verified |

## Limitations

Feature phases 1–29 remain in progress; new models, notebooks, importer, and modular frontend workflows are unverified until their respective phases execute. External archives requiring auth/non-open downloads (UK-DALE, REDD, REFIT) remain BLOCKED unless provided locally.
