// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;

interface IResearchPool {
    struct Quote {
        uint256 amountOutRaw;
        uint256 feeOutRaw;
        uint256 adminOutRaw;
        uint256 effectiveFeeRaw;
    }
    function quoteExactIn(uint8 tokenIn, uint256 amountInRaw) external view returns (Quote memory);
    function swapExactIn(uint8 tokenIn, uint256 amountInRaw, uint256 minOutRaw,
        uint256 deadline, address recipient) external returns (uint256 amountOutRaw);
    function getPoolState() external view returns (uint256[2] memory lpReservesRaw,
        uint256[2] memory adminBalancesRaw, uint256[2] memory surplusRaw, uint256 aWad);
    function setAFromController(uint256 nextAWad) external;
}
