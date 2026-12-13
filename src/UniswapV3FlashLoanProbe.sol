// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

interface IAaveV3PoolSwap {
    function flashLoanSimple(address receiverAddress, address asset, uint256 amount, bytes calldata params, uint16 referralCode) external;
}

interface IERC20Swap {
    function approve(address spender, uint256 amount) external returns (bool);
    function balanceOf(address account) external view returns (uint256);
}

interface IUniswapV3SwapRouter02 {
    struct ExactInputSingleParams {
        address tokenIn;
        address tokenOut;
        uint24 fee;
        address recipient;
        uint256 amountIn;
        uint256 amountOutMinimum;
        uint160 sqrtPriceLimitX96;
    }
    function exactInputSingle(ExactInputSingleParams calldata params) external payable returns (uint256 amountOut);
}

/// @notice Fork-test-only Aave -> Uniswap V3 -> Uniswap V3 -> Aave cycle.
/// @dev NOT production-ready: no oracle, dynamic quote guard, deadline, or live execution path.
contract UniswapV3FlashLoanProbe {
    address public immutable owner;
    IAaveV3PoolSwap public immutable pool;
    IUniswapV3SwapRouter02 public immutable router;
    address public immutable usdc;
    address public immutable weth;

    uint256 public lastWethOut;
    uint256 public lastUsdcOut;
    uint256 public lastPremium;

    error NotOwner();
    error NotPool();
    error InvalidCallback();
    error TokenApprovalFailed();
    error EmptySwapOutput();

    constructor(address pool_, address router_, address usdc_, address weth_) {
        owner = msg.sender;
        pool = IAaveV3PoolSwap(pool_);
        router = IUniswapV3SwapRouter02(router_);
        usdc = usdc_;
        weth = weth_;
    }

    function start(
        uint256 amount,
        uint24 feeTier,
        uint256 minWethOut,
        uint256 minUsdcOut
    ) external {
        if (msg.sender != owner) revert NotOwner();
        bytes memory params = abi.encode(feeTier, minWethOut, minUsdcOut);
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
        if (asset != usdc || initiator != address(this) || amount == 0) revert InvalidCallback();

        (uint24 feeTier, uint256 minWethOut, uint256 minUsdcOut) =
            abi.decode(params, (uint24, uint256, uint256));

        _approve(usdc, address(router), amount);
        uint256 wethOut = router.exactInputSingle(
            IUniswapV3SwapRouter02.ExactInputSingleParams({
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
        uint256 usdcOut = router.exactInputSingle(
            IUniswapV3SwapRouter02.ExactInputSingleParams({
                tokenIn: weth,
                tokenOut: usdc,
                fee: feeTier,
                recipient: address(this),
                amountIn: wethOut,
                amountOutMinimum: minUsdcOut,
                sqrtPriceLimitX96: 0
            })
        );
        if (usdcOut == 0) revert EmptySwapOutput();

        lastWethOut = wethOut;
        lastUsdcOut = usdcOut;
        lastPremium = premium;

        _approve(usdc, address(pool), amount + premium);
        return true;
    }

    function _approve(address token, address spender, uint256 amount) private {
        if (!IERC20Swap(token).approve(spender, 0)) revert TokenApprovalFailed();
        if (!IERC20Swap(token).approve(spender, amount)) revert TokenApprovalFailed();
    }
}
