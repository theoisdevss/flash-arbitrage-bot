// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {Test} from "forge-std/Test.sol";
import {FlashLoanProbe} from "../src/FlashLoanProbe.sol";
import {UniswapV3FlashLoanProbe} from "../src/UniswapV3FlashLoanProbe.sol";
import {GuardedUniswapV3FlashLoanExecutor} from "../src/GuardedUniswapV3FlashLoanExecutor.sol";

interface IAavePoolView {
    function FLASHLOAN_PREMIUM_TOTAL() external view returns (uint128);
}

interface IERC20View {
    function balanceOf(address account) external view returns (uint256);
}

interface IUniswapV3FactoryView {
    function getPool(address tokenA, address tokenB, uint24 fee) external view returns (address);
}

interface IUniswapV3PoolView {
    function liquidity() external view returns (uint128);
}

contract FlashLoanProbeForkTest is Test {
    address private constant BASE_AAVE_V3_POOL =
        0xA238Dd80C259a72e81d7e4664a9801593F98d1c5;
    address private constant BASE_USDC =
        0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913;
    address private constant BASE_WETH =
        0x4200000000000000000000000000000000000006;
    address private constant UNISWAP_V3_FACTORY =
        0x33128a8fC17869897dcE68Ed026d694621f6FDfD;
    address private constant UNISWAP_V3_SWAP_ROUTER_02 =
        0x2626664c2603336E57B271c5C0b26F421741e481;

    function testAaveFlashLoanCallbackAndRepaymentOnBaseFork() public {
        vm.createSelectFork(vm.envString("BASE_RPC_URL"));

        uint256 amount = 10_000 * 1e6;
        uint256 premiumBps = IAavePoolView(BASE_AAVE_V3_POOL).FLASHLOAN_PREMIUM_TOTAL();
        uint256 premium = (amount * premiumBps + 5_000) / 10_000;

        FlashLoanProbe receiver = new FlashLoanProbe(BASE_AAVE_V3_POOL, BASE_USDC);

        uint256 feeBuffer = premium + 1e6;
        deal(BASE_USDC, address(receiver), feeBuffer);

        receiver.start(amount);

        uint256 finalBalance = IERC20View(BASE_USDC).balanceOf(address(receiver));
        assertEq(finalBalance, feeBuffer - premium, "Aave did not collect exact principal + premium");
    }

    function testAaveFlashLoanTwoUniswapSwapsAndRepaymentOnBaseFork() public {
        vm.createSelectFork(vm.envString("BASE_RPC_URL"));

        uint256 amount = 10_000 * 1e6;
        uint24 feeTier = _findLiquidPoolFeeTier();
        uint256 premiumBps = IAavePoolView(BASE_AAVE_V3_POOL).FLASHLOAN_PREMIUM_TOTAL();
        uint256 premium = (amount * premiumBps + 5_000) / 10_000;

        UniswapV3FlashLoanProbe receiver = new UniswapV3FlashLoanProbe(
            BASE_AAVE_V3_POOL,
            UNISWAP_V3_SWAP_ROUTER_02,
            BASE_USDC,
            BASE_WETH
        );

        // Fork-only loss buffer: covers pool fees/price impact and Aave premium.
        // It is created in local test state and is not real USDC.
        uint256 startingBuffer = 2_000 * 1e6;
        deal(BASE_USDC, address(receiver), startingBuffer);

        // Minimums of 1 raw unit are intentionally permissive for this plumbing test.
        // Profitability/slippage guards are a separate required stage before any live use.
        receiver.start(amount, feeTier, 1, 1);

        uint256 finalBalance = IERC20View(BASE_USDC).balanceOf(address(receiver));
        uint256 expectedBalance = startingBuffer + receiver.lastUsdcOut() - amount - premium;

        assertGt(receiver.lastWethOut(), 0, "USDC-to-WETH swap returned zero");
        assertGt(receiver.lastUsdcOut(), 0, "WETH-to-USDC swap returned zero");
        assertEq(finalBalance, expectedBalance, "Aave principal and premium accounting mismatch");

        emit log_named_uint("Uniswap V3 fee tier", feeTier);
        emit log_named_uint("USDC principal", amount);
        emit log_named_uint("WETH output (wei)", receiver.lastWethOut());
        emit log_named_uint("USDC returned", receiver.lastUsdcOut());
        emit log_named_uint("Aave premium (USDC raw)", premium);
        emit log_named_int(
            "Net cycle result before gas (USDC raw)",
            int256(receiver.lastUsdcOut()) - int256(amount) - int256(premium)
        );
    }


    function testCompareAllLiquidUniswapV3FeeTiersOnBaseFork() public {
        vm.createSelectFork(vm.envString("BASE_RPC_URL"));

        uint24[4] memory tiers = [uint24(100), uint24(500), uint24(3000), uint24(10000)];
        uint256 amount = 10_000e6;
        uint256 premiumBps = IAavePoolView(BASE_AAVE_V3_POOL).FLASHLOAN_PREMIUM_TOTAL();
        uint256 premium = (amount * premiumBps + 5_000) / 10_000;
        uint256 successfulRoutes;

        for (uint256 i = 0; i < tiers.length; i++) {
            address poolAddress = IUniswapV3FactoryView(UNISWAP_V3_FACTORY).getPool(
                BASE_USDC, BASE_WETH, tiers[i]
            );
            if (poolAddress == address(0) || IUniswapV3PoolView(poolAddress).liquidity() == 0) {
                emit log_named_uint("Skipped unavailable fee tier", tiers[i]);
                continue;
            }

            UniswapV3FlashLoanProbe receiver = new UniswapV3FlashLoanProbe(
                BASE_AAVE_V3_POOL,
                UNISWAP_V3_SWAP_ROUTER_02,
                BASE_USDC,
                BASE_WETH
            );
            deal(BASE_USDC, address(receiver), 2_000e6);

            try receiver.start(amount, tiers[i], 1, 1) {
                successfulRoutes++;
                int256 netBeforeGas =
                    int256(receiver.lastUsdcOut()) - int256(amount) - int256(premium);
                emit log_named_uint("Compared Uniswap V3 fee tier", tiers[i]);
                emit log_named_uint("Returned USDC", receiver.lastUsdcOut());
                emit log_named_int("Net result before gas (USDC raw)", netBeforeGas);
            } catch {
                emit log_named_uint("Fee tier swap reverted", tiers[i]);
            }
        }

        assertGt(successfulRoutes, 0, "No Uniswap V3 fee tier completed both swaps");
    }

    function testProfitFloorIncludesPrincipalPremiumAndTargetProfit() public {
        GuardedUniswapV3FlashLoanExecutor receiver = new GuardedUniswapV3FlashLoanExecutor(
            BASE_AAVE_V3_POOL,
            UNISWAP_V3_SWAP_ROUTER_02,
            BASE_USDC,
            BASE_WETH
        );

        assertEq(
            receiver.minimumUsdcOut(10_000e6, 5e6, 1e6),
            10_006e6,
            "Minimum output must cover principal, premium, and target profit"
        );
    }

    function testGuardedExecutorRejectsAnImpossibleProfitFloorOnBaseFork() public {
        vm.createSelectFork(vm.envString("BASE_RPC_URL"));

        GuardedUniswapV3FlashLoanExecutor receiver = new GuardedUniswapV3FlashLoanExecutor(
            BASE_AAVE_V3_POOL,
            UNISWAP_V3_SWAP_ROUTER_02,
            BASE_USDC,
            BASE_WETH
        );

        uint24 feeTier = _findLiquidPoolFeeTier();
        vm.expectRevert();
        receiver.start(
            10_000e6,
            feeTier,
            1,
            type(uint128).max,
            block.timestamp + 300
        );
    }

    function _findLiquidPoolFeeTier() private view returns (uint24) {
        uint24[4] memory tiers = [uint24(100), uint24(500), uint24(3000), uint24(10000)];
        for (uint256 i = 0; i < tiers.length; i++) {
            address poolAddress = IUniswapV3FactoryView(UNISWAP_V3_FACTORY).getPool(
                BASE_USDC, BASE_WETH, tiers[i]
            );
            if (poolAddress != address(0) && IUniswapV3PoolView(poolAddress).liquidity() > 0) {
                return tiers[i];
            }
        }
        revert("No liquid Uniswap V3 USDC/WETH pool found");
    }
}
