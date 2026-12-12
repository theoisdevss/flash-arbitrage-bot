// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {Test} from "forge-std/Test.sol";
import {FlashLoanProbe} from "../src/FlashLoanProbe.sol";

interface IAavePoolView {
    function FLASHLOAN_PREMIUM_TOTAL() external view returns (uint128);
}

interface IERC20View {
    function balanceOf(address account) external view returns (uint256);
}

contract FlashLoanProbeForkTest is Test {
    address private constant BASE_AAVE_V3_POOL =
        0xA238Dd80C259a72e81d7e4664a9801593F98d1c5;
    address private constant BASE_USDC =
        0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913;

    function testAaveFlashLoanCallbackAndRepaymentOnBaseFork() public {
        vm.createSelectFork(vm.envString("BASE_RPC_URL"));

        uint256 amount = 10_000 * 1e6;
        uint256 premiumBps = IAavePoolView(BASE_AAVE_V3_POOL).FLASHLOAN_PREMIUM_TOTAL();
        uint256 premium = (amount * premiumBps + 5_000) / 10_000;

        FlashLoanProbe receiver = new FlashLoanProbe(BASE_AAVE_V3_POOL, BASE_USDC);

        // Seed ONLY the fee buffer in local fork state; no real funds move.
        uint256 feeBuffer = premium + 1e6;
        deal(BASE_USDC, address(receiver), feeBuffer);

        receiver.start(amount);

        uint256 finalBalance = IERC20View(BASE_USDC).balanceOf(address(receiver));
        assertEq(finalBalance, feeBuffer - premium, "Aave did not collect exact principal + premium");
    }
}
