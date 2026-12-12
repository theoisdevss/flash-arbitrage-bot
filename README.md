# Flash Arbitrage Bot

Read-only research and simulation for Base. Simulated principal: 10,000 USDC.

## Current safety boundary
- No wallet connection, private keys, signing, approvals, transaction submission, or live execution.
- The scheduled monitor obtains two sequential KyberSwap quotes. These are not an atomic flash-loan simulation and do not establish executable profit.
- `preflight.py` checks Base RPC chain identity, latest block, canonical USDC/WETH contract code, and sequential quote availability. It explicitly reports atomic execution readiness as false.
- Never treat a positive quote estimate as realized or executable profit.

## Aave flash-loan probe (local fork only)

A minimal Solidity probe now targets the official Aave V3 Base Pool address from the Aave address book. The Foundry test forks Base, requests a 10,000 USDC `flashLoanSimple`, validates the callback, and verifies repayment of principal plus the premium. It funds only the fee buffer in the local fork state.

This is a lender callback/repayment test only: it does **not** execute either swap, prove arbitrage profitability, deploy a contract, or send a transaction to Base. GitHub Actions runs it with `forge test --fork-url`; there is no `forge script --broadcast` step.

Run locally (requires Foundry and a Base RPC URL):
```bash
BASE_RPC_URL=https://mainnet.base.org forge test --fork-url "$BASE_RPC_URL" --match-path test/FlashLoanProbe.t.sol -vvv
```

## Run locally
```bash
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python monitor.py
python preflight.py
```
Optional environment variables: `BASE_RPC_URL`, `KYBER_CLIENT_ID`. Do not commit API keys or private credentials.

## Cloud monitoring
GitHub Actions runs hourly on a best-effort schedule. The dashboard reads `data/latest.json` and `data/history.json`. A dashboard refresh reloads saved data; it does not start a new cloud run. Manual scans are available through Actions → Hourly read-only quote monitor → Run workflow.

## What is still required before any live execution
1. Verify the lender deployment, live reserve liquidity, and fee directly on Base at a pinned block. Aave documents that a flash loan and its repayment occur within one transaction; the receiver contract must implement the callback and approve repayment. See https://aave.com/docs/aave-v3/guides/flash-loans.
2. Verify actual DEX pool/router addresses and ABIs on Base; quotes must be for distinct executable pools and exact calldata.
3. Build and independently review a minimal receiver/executor contract with strict token, lender, router, slippage, deadline, profit-floor, and owner controls.
4. Run a local Base fork against a pinned block using real deployed contracts and a full borrow → swaps → repay path. Record gas, L1 data fee, operator fee if applicable, and final balance.
5. Fuzz and test reverts, malicious callbacks, approvals, token behavior, stale blocks, and failed repayment. Audit before deployment.
6. Only after those gates pass: testnet deployment, user-controlled signing, explicit per-transaction approval, and limited-value staged tests. Automatic live execution is not enabled.

No live contract is deployed by this repository. Do not deposit funds or share seed phrases/private keys.
