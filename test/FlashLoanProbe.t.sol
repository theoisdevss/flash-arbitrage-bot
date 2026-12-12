// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {FlashLoanProbe} from "../src/FlashLoanProbe.sol";

interface Vm {
    function createSelectFork(string calldata url) external returns (uint256 forkId);
    function envString(string calldata name) external returns (string memory value);
    function deal(address token, address to, uint256 give, bool adjust) external;
}

interface IAavePoolView {
    function FLASHLOAN_PREMIUM_TOTAL() external view returns (uint128);
}

interface IERC20View {
    function balanceOf(address account) external view returns (uint256);
}

contract FlashLoanProbeForkTest {
    Vm private constant vm = Vm(address(uint160(uint256(keccak256("hevm cheat code")))));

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

        // Fund ONLY the fee buffer in the local fork state; no real funds move.
        uint256 feeBuffer = premium + 1e6;
        vm.deal(BASE_USDC, address(receiver), feeBuffer, false);

        receiver.start(amount);

        uint256 finalBalance = IERC20View(BASE_USDC).balanceOf(address(receiver));
        require(finalBalance == feeBuffer - premium, "Aave did not collect exact principal + premium");
    }
}
