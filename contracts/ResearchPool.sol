// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;
import {IERC20} from "@openzeppelin/contracts/token/ERC20/IERC20.sol";
import {IERC20Metadata} from "@openzeppelin/contracts/token/ERC20/extensions/IERC20Metadata.sol";
import {SafeERC20} from "@openzeppelin/contracts/token/ERC20/utils/SafeERC20.sol";
import {ReentrancyGuard} from "@openzeppelin/contracts/utils/ReentrancyGuard.sol";
import {Math} from "@openzeppelin/contracts/utils/math/Math.sol";
import {ResearchMath} from "./ResearchMath.sol";
import {IResearchPool} from "./interfaces/IResearchPool.sol";

contract ResearchPool is IResearchPool, ReentrancyGuard {
    using SafeERC20 for IERC20;
    uint256 private constant F = 1e10;
    uint256 private constant WAD = 1e18;
    address public immutable admin;
    IERC20[2] public tokens;
    uint256[2] public scales;
    uint256[2] public lpReservesRaw;
    uint256[2] public adminBalancesRaw;
    uint256[2] public surplusRaw;
    uint256 public aWad;
    uint256 public immutable baseFeeRaw;
    uint256 public immutable adminShareRaw;
    uint256 public immutable offpegMultiplierRaw;
    bool public immutable isV2;
    bool public initialized;
    address public controller;
    uint256 public swapCount;
    error Unauthorized();
    error BadInput();
    error Locked();
    error Expired();
    error Slippage();
    error UnsupportedToken();
    event Swap(uint256 indexed swapId, address indexed trader, uint8 indexed tokenIn,
        uint256 amountInRaw, uint256 amountOutRaw, uint256 feeOutRaw,
        uint256 adminOutRaw, uint256 effectiveFeeRaw, uint256 aWad);
    event AChanged(uint256 beforeAWad, uint256 afterAWad);

    constructor(address[2] memory tokenAddresses, uint256 initialAWad, uint256 feeRaw,
        uint256 adminShare, uint256 multiplier, bool v2) {
        if (tokenAddresses[0] == tokenAddresses[1] || tokenAddresses[0] == address(0)
            || tokenAddresses[1] == address(0) || initialAWad < WAD || initialAWad > 10000*WAD
            || feeRaw >= F || adminShare > F || multiplier < F || multiplier > 10*F
            || feeRaw*multiplier/F >= F || (v2 && (adminShare != 0 || multiplier != F))) revert BadInput();
        admin = msg.sender;
        for (uint256 i; i < 2; ++i) {
            tokens[i] = IERC20(tokenAddresses[i]);
            uint8 dec = IERC20Metadata(tokenAddresses[i]).decimals();
            if (dec > 18) revert BadInput();
            scales[i] = 10**(18-dec);
        }
        aWad = initialAWad;
        baseFeeRaw = feeRaw;
        adminShareRaw = adminShare;
        offpegMultiplierRaw = multiplier;
        isV2 = v2;
    }

    function setController(address who) external {
        if (msg.sender != admin) revert Unauthorized();
        if (initialized || controller != address(0) || who == address(0) || isV2) revert Locked();
        controller = who;
    }

    function initializeLiquidity(uint256 amount0Raw, uint256 amount1Raw) external nonReentrant {
        if (msg.sender != admin) revert Unauthorized();
        if (initialized) revert Locked();
        uint256[2] memory amounts = [amount0Raw,amount1Raw];
        initialized = true;
        for (uint256 i; i < 2; ++i) {
            if (amounts[i] == 0 || amounts[i]*scales[i] > 1e27) revert BadInput();
            uint256 beforeBal = tokens[i].balanceOf(address(this));
            surplusRaw[i] = beforeBal;
            tokens[i].safeTransferFrom(msg.sender, address(this), amounts[i]);
            if (tokens[i].balanceOf(address(this))-beforeBal != amounts[i]) revert UnsupportedToken();
            lpReservesRaw[i] = amounts[i];
        }
    }

    function quoteExactIn(uint8 i, uint256 amount) public view returns (Quote memory q) {
        if (!initialized || i > 1 || amount == 0) revert BadInput();
        uint8 j = 1-i;
        if ((lpReservesRaw[i]+amount)*scales[i] > 1e27) revert BadInput();
        if (isV2) {
            uint256 weighted = amount*(F-baseFeeRaw);
            q.amountOutRaw = Math.mulDiv(weighted, lpReservesRaw[j], lpReservesRaw[i]*F+weighted);
            q.effectiveFeeRaw = baseFeeRaw;
        } else {
            uint256 x = lpReservesRaw[i]*scales[i];
            uint256 y = lpReservesRaw[j]*scales[j];
            uint256 d = ResearchMath.getD(lpReservesRaw[0]*scales[0],lpReservesRaw[1]*scales[1],aWad);
            uint256 xNew = x+amount*scales[i];
            uint256 yNew = ResearchMath.getY(xNew,d,aWad);
            if (y <= yNew+1) revert BadInput();
            uint256 gross = y-yNew-1;
            q.effectiveFeeRaw = ResearchMath.dynamicFee((x+xNew)/2, (y+yNew)/2,
                baseFeeRaw, offpegMultiplierRaw);
            uint256 feeNorm = Math.mulDiv(gross, q.effectiveFeeRaw, F);
            uint256 adminNorm = Math.mulDiv(feeNorm, adminShareRaw, F);
            q.amountOutRaw = (gross-feeNorm)/scales[j];
            q.feeOutRaw = feeNorm/scales[j];
            q.adminOutRaw = adminNorm/scales[j];
        }
        if (q.amountOutRaw == 0 || q.amountOutRaw+q.adminOutRaw >= lpReservesRaw[j]) revert BadInput();
    }

    function swapExactIn(uint8 i, uint256 amount, uint256 minOut, uint256 deadline, address recipient)
        external nonReentrant returns (uint256) {
        if (block.timestamp > deadline) revert Expired();
        if (recipient == address(0) || recipient == address(this)) revert BadInput();
        Quote memory q = quoteExactIn(i,amount);
        if (q.amountOutRaw < minOut) revert Slippage();
        uint8 j = 1-i;
        for (uint256 k; k < 2; ++k) {
            uint256 physical = tokens[k].balanceOf(address(this));
            uint256 accounted = lpReservesRaw[k]+adminBalancesRaw[k];
            if (physical < accounted) revert UnsupportedToken();
            surplusRaw[k] = physical-accounted;
        }
        uint256 beforeIn = tokens[i].balanceOf(address(this));
        tokens[i].safeTransferFrom(msg.sender,address(this),amount);
        if (tokens[i].balanceOf(address(this))-beforeIn != amount) revert UnsupportedToken();
        lpReservesRaw[i] += amount;
        lpReservesRaw[j] -= q.amountOutRaw+q.adminOutRaw;
        adminBalancesRaw[j] += q.adminOutRaw;
        uint256 beforeOut = tokens[j].balanceOf(recipient);
        tokens[j].safeTransfer(recipient,q.amountOutRaw);
        if (tokens[j].balanceOf(recipient)-beforeOut != q.amountOutRaw) revert UnsupportedToken();
        emit Swap(++swapCount,msg.sender,i,amount,q.amountOutRaw,q.feeOutRaw,q.adminOutRaw,
            q.effectiveFeeRaw,aWad);
        return q.amountOutRaw;
    }

    function setAFromController(uint256 nextA) external {
        if (msg.sender != controller) revert Unauthorized();
        if (!initialized || nextA < WAD || nextA > 10000*WAD) revert BadInput();
        emit AChanged(aWad,nextA);
        aWad = nextA;
    }

    function getPoolState() external view returns (uint256[2] memory, uint256[2] memory,
        uint256[2] memory, uint256) {
        uint256[2] memory actualSurplus;
        for (uint256 i; i < 2; ++i)
            actualSurplus[i] = tokens[i].balanceOf(address(this))-lpReservesRaw[i]-adminBalancesRaw[i];
        return (lpReservesRaw,adminBalancesRaw,actualSurplus,aWad);
    }
}
