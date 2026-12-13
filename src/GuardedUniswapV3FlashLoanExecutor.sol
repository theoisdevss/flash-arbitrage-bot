// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

interface IAaveV3PoolGuarded {
    function flashLoanSimple(
        address receiverAddress,
        address asset,
        uint256 amount,
        bytes calldata params,
        uint16 referralCode
    ) external;
}

interface IERC20Guarded {
    function approve(address spender, uint256 amount) external returns (bool);
    function transfer(address to, uint256 amount) external returns (bool);
}

interface IUniswapV3Router02Guarded {
    struct ExactInputSingleParams {
        address tokenIn;
        address tokenOut;
        uint24 fee;
        address recipient;
        uint256 amountIn;
        uint256 amountOutMinimum;
        uint160 sqrtPriceLimitX96;
    }

    function exactInputSingle(ExactInputSingleParams calldata params)
        external
        payable
        returns (uint256 amountOut);
}

/// @notice Simulation-stage Aave -> Uniswap V3 -> Aave executor with a hard USDC profit floor.
/// @dev Not audited or approved for live deployment. No transaction is sent by the tests.
contract GuardedUniswapV3FlashLoanExecutor {
    address public immutable owner;
    IAaveV3PoolGuarded public immutable pool;
    IUniswapV3Router02Guarded public immutable router;
    address public immutable usdc;
    address public immutable weth;

    uint256 public lastWethOut;
    uint256 public lastUsdcOut;
    uint256 public lastPremium;

    error NotOwner();
    error NotPool();
    error InvalidCallback();
    error InvalidDeadline();
    error TokenApprovalFailed();
    error TokenTransferFailed();
    error EmptySwapOutput();
    error UnsupportedToken();

    constructor(address pool_, address router_, address usdc_, address weth_) {
        owner = msg.sender;
        pool = IAaveV3PoolGuarded(pool_);
        router = IUniswapV3Router02Guarded(router_);
        usdc = usdc_;
        weth = weth_;
    }

    function start(
        uint256 amount,
        uint24 feeTier,
        uint256 minWethOut,
        uint256 minProfit,
        uint256 deadline
    ) external {
        if (msg.sender != owner) revert NotOwner();
        if (deadline <= block.timestamp || deadline > block.timestamp + 300) {
            revert InvalidDeadline();
        }

        bytes memory params = abi.encode(feeTier, minWethOut, minProfit, deadline);
        pool.flashLoanSimple(address(this), usdc, amount, params, 0);
    }

    function executeOperation(
        address asset,
        uint256 amount,
        uint256 premium,
        address initiator,
        bytes calldata params
    ) external returns (bool) {
        if (msg.sender != address(pool)) revert NotPool();
        if (asset != usdc || initiator != address(this) || amount == 0) {
            revert InvalidCallback();
        }

        (uint24 feeTier, uint256 minWethOut, uint256 minProfit, uint256 deadline) =
            abi.decode(params, (uint24, uint256, uint256, uint256));
        if (block.timestamp > deadline) revert InvalidDeadline();

        _approve(usdc, address(router), amount);
        uint256 wethOut = router.exactInputSingle(
            IUniswapV3Router02Guarded.ExactInputSingleParams({
                tokenIn: usdc,
                tokenOut: weth,
                fee: feeTier,
                recipient: address(this),
                amountIn: amount,
                amountOutMinimum: minWethOut,
                sqrtPriceLimitX96: 0
            })
        );
        if (wethOut == 0) revert EmptySwapOutput();

        _approve(weth, address(router), wethOut);
        uint256 requiredUsdcOut = minimumUsdcOut(amount, premium, minProfit);
        uint256 usdcOut = router.exactInputSingle(
            IUniswapV3Router02Guarded.ExactInputSingleParams({
                tokenIn: weth,
                tokenOut: usdc,
                fee: feeTier,
                recipient: address(this),
                amountIn: wethOut,
                amountOutMinimum: requiredUsdcOut,
                sqrtPriceLimitX96: 0
            })
        );
        if (usdcOut < requiredUsdcOut) revert EmptySwapOutput();

        lastWethOut = wethOut;
        lastUsdcOut = usdcOut;
        lastPremium = premium;

        _approve(usdc, address(pool), amount + premium);
        return true;
    }

    /// @notice Minimum second-leg output needed to repay Aave and retain the requested profit.
    function minimumUsdcOut(uint256 principal, uint256 premium, uint256 minProfit)
        public
        pure
        returns (uint256)
    {
        return principal + premium + minProfit;
    }

    function withdraw(address token, address to, uint256 amount) external {
        if (msg.sender != owner) revert NotOwner();
        if (token != usdc && token != weth) revert UnsupportedToken();
        if (to == address(0) || !IERC20Guarded(token).transfer(to, amount)) {
            revert TokenTransferFailed();
        }
    }

    function _approve(address token, address spender, uint256 amount) private {
        if (!IERC20Guarded(token).approve(spender, 0)) revert TokenApprovalFailed();
        if (!IERC20Guarded(token).approve(spender, amount)) revert TokenApprovalFailed();
    }
}
