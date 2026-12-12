// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

/// @notice Minimal Aave V3 flash-loan callback probe.
/// @dev This contract deliberately performs NO swaps. It only validates the
///      lender callback and repayment path on a local Base fork.
interface IAaveV3Pool {
    function flashLoanSimple(
        address receiverAddress,
        address asset,
        uint256 amount,
        bytes calldata params,
        uint16 referralCode
    ) external;

    function FLASHLOAN_PREMIUM_TOTAL() external view returns (uint128);
}

interface IERC20Probe {
    function approve(address spender, uint256 amount) external returns (bool);
}

contract FlashLoanProbe {
    IAaveV3Pool public immutable pool;
    address public immutable asset;
    address public immutable owner;

    error NotOwner();
    error NotPool();
    error InvalidCallback();
    error ApprovalFailed();

    constructor(address pool_, address asset_) {
        pool = IAaveV3Pool(pool_);
        asset = asset_;
        owner = msg.sender;
    }

    function start(uint256 amount) external {
        if (msg.sender != owner) revert NotOwner();
        pool.flashLoanSimple(address(this), asset, amount, bytes(""), 0);
    }

    function executeOperation(
        address asset_,
        uint256 amount,
        uint256 premium,
        address initiator,
        bytes calldata
    ) external returns (bool) {
        if (msg.sender != address(pool)) revert NotPool();
        if (asset_ != asset || initiator != address(this) || amount == 0) {
            revert InvalidCallback();
        }

        if (!IERC20Probe(asset).approve(address(pool), amount + premium)) {
            revert ApprovalFailed();
        }
        return true;
    }
}
