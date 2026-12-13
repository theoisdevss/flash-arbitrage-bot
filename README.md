# Flash Arbitrage Bot

Read-only research and simulation for Base. Simulated principal: 10,000 USDC.

## Current safety boundary
- No wallet connection, private keys, signing, approvals by a user, transaction submission, or live execution.
- The scheduled monitor obtains sequential KyberSwap quotes. These are not an atomic flash-loan simulation and do not establish executable profit.
- The triangle scanner now evaluates USDC → DAI → WETH → USDC and USDC → USDT → WETH → USDC using three sequential aggregator quotes per path. DAI and USDT are candidate intermediates only; a quote failure is recorded and no token is assumed liquid merely because its address is known.
- Triangle estimates add all three quoted gas estimates and the configured flash-loan premium, but remain discovery-only and are not atomic execution results.
- The cross-DEX scanner requests source-filtered quotes using KyberSwap's official DEX IDs: `uniswapv3`, `aerodrome-cl`, `pancake-v3`, and `sushiswap-v3`. It compares buy-on-A / sell-on-B routes in both directions and accepts a leg only when the returned API route confirms the requested source.
- KyberSwap's API documents `includedSources` as a DEX-source filter. The configured source identifiers are runtime-validated against the returned route; unavailable or mismatched sources are reported as errors, not silently treated as valid.
- `preflight.py` checks Base RPC chain identity, latest block, canonical USDC/WETH contract code, and sequential quote availability. It explicitly reports atomic execution readiness as false.
- Never treat a positive quote estimate as realized or executable profit.

## Research references
This implementation borrows architectural ideas, not copied execution code, from:
- [loxlid/flasharb](https://github.com/loxlid/flasharb): scanner / profitability / executor separation and configurable cross-DEX routes (MIT).
- [zasulskii/dex-arbitrage-bot](https://github.com/zasulskii/dex-arbitrage-bot): pool-state monitoring, bidirectional comparisons, and explicit handling of concentrated-liquidity math.
- [rahulkhunte/flasharb-base](https://github.com/rahulkhunte/flasharb-base): Base-specific multi-DEX discovery and pre-broadcast simulation concepts.

External repositories are research references, not security audits. Their contract addresses, deployments, and claims are not trusted without independent verification.

## Base fork tests

The Foundry suite now covers:
1. Aave V3 Base `flashLoanSimple` callback and principal-plus-premium repayment.
2. A full local-fork cycle: borrow 10,000 USDC → Uniswap V3 USDC/WETH swap → WETH/USDC swap → Aave repayment.
3. A deterministic profit-floor calculation and a fork test that confirms the guarded executor rejects an impossible minimum-profit requirement.
4. Comparison of the four Uniswap V3 fee tiers for the USDC/WETH pool, using a Base fork.

The two-swap plumbing test is deliberately permissive and uses a fork-only USDC buffer. Its latest observed cycle returned 9,998.005090 USDC from the 10,000 USDC principal; Aave premium was 5 USDC. That is a loss of 6.994910 USDC before gas. It proves the callback and swap path can execute on the fork, **not** that the route is profitable.

The four-tier comparison also returned losses before gas:
- 0.01% tier: -6.994910 USDC
- 0.05% tier: -14.993809 USDC
- 0.30% tier: -64.909420 USDC
- 1.00% tier: -202.993535 USDC

The new `GuardedUniswapV3FlashLoanExecutor` sets the second swap's minimum output to principal + current Aave premium + requested minimum profit. It also enforces a short deadline. The caller must set the profit floor high enough to cover gas, L1 data fees, and the desired net profit. It is simulation-stage code, not audited or approved for deployment.

GitHub Actions runs `forge test --fork-url`; there is no `forge script --broadcast` step. No transactions are sent to Base.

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
GitHub Actions runs hourly on a best-effort schedule. The dashboard reads `data/latest.json` and `data/history.json`, and now displays separate cross-DEX and three-leg triangle tables. A dashboard refresh reloads saved data; it does not start a new cloud run. Manual scans are available through Actions → Hourly read-only quote monitor → Run workflow.

## What is still required before any live execution
1. Verify the lender deployment, live reserve liquidity, and fee directly on Base at a pinned block. Aave documents that a flash loan and its repayment occur within one transaction; the receiver contract must implement the callback and approve repayment. See https://aave.com/docs/aave-v3/guides/flash-loans.
2. Verify actual DEX pool/router addresses and ABIs on Base; quotes must be for distinct executable pools and exact calldata.
3. Independently review the receiver/executor contract with strict token, lender, router, slippage, deadline, profit-floor, and owner controls.
4. Run a local Base fork against a pinned block using real deployed contracts and a full borrow → swaps → repay path. Record gas, L1 data fee, operator fee if applicable, and final balance.
5. Fuzz and test reverts, malicious callbacks, approvals, token behavior, stale blocks, and failed repayment. Audit before deployment.
6. Only after those gates pass: testnet deployment, user-controlled signing, explicit per-transaction approval, and limited-value staged tests. Automatic live execution is not enabled.

No live contract is deployed by this repository. Do not deposit funds or share seed phrases/private keys.
