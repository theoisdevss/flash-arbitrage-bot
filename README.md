# Flash Arbitrage Bot

Read-only arbitrage research and simulation for Base.

## Safety scope
- Simulated principal: 10,000 USDC.
- No wallet connection, private keys, signing, transaction submission, or live execution.
- Quotes and estimated costs are informational; sequential quotes do not prove an atomic flash-loan opportunity.
- A positive simulated result is not a guarantee of executable profit.

## Dashboard
Open `dashboard.html` after enabling GitHub Pages for this repository (Settings → Pages → Deploy from a branch → main → /(root)). The dashboard reads `data/latest.json` and `data/history.json`, which the scheduled workflow updates after each successful run. If Pages is not enabled, the file can still be previewed from the repository, but its live data fetch requires it to be served from the same origin.

## Local development
Python 3.11+ is recommended.

```bash
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python monitor.py
```

## Cloud monitoring
GitHub Actions runs on an hourly schedule (best-effort; not guaranteed real-time or always-on). Each run stores the latest result and keeps up to 500 history rows in the repository, plus a 7-day run artifact.

Dashboard workflow is also triggered by code changes outside the generated `data/` folder, so the data-only commit does not create a loop.
