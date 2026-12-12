# Flash Arbitrage Bot

Read-only arbitrage research and simulation for Base.

## Safety scope
- Simulated principal: 10,000 USDC.
- No wallet connection, private keys, signing, transaction submission, or live execution.
- Quotes and estimated costs are informational; sequential quotes do not prove an atomic flash-loan opportunity.
- A positive simulated result is not a guarantee of executable profit.

## Current status
Project bootstrap. The next milestone is a cloud-scheduled, read-only quote monitor with explicit provider/error handling, net-profit calculations, tests, and a dashboard/API.

## Local development
Python 3.11+ is recommended.

```bash
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
```

## Cloud monitoring
A scheduled GitHub Actions workflow will be added after the monitor and tests are ready. GitHub Actions scheduling is best-effort and is not a guaranteed always-on service.
