// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;
import {IERC20} from "@openzeppelin/contracts/token/ERC20/IERC20.sol";
import {IERC20Metadata} from "@openzeppelin/contracts/token/ERC20/extensions/IERC20Metadata.sol";
import {SafeERC20} from "@openzeppelin/contracts/token/ERC20/utils/SafeERC20.sol";
import {ReentrancyGuard} from "@openzeppelin/contracts/utils/ReentrancyGuard.sol";
import {Math} from "@openzeppelin/contracts/utils/math/Math.sol";
import {ScenarioOracle,ScenarioClock} from "./Scenario.sol";

contract ExternalMarketMock is ReentrancyGuard {
    using SafeERC20 for IERC20;
    IERC20[2] public tokens;
    ScenarioOracle public immutable oracle;
    ScenarioClock public immutable clock;
    address public immutable feeAccount;
    uint256 public immutable feeRaw;
    event ExternalLeg(address indexed trader, uint8 tokenOut, uint256 outRaw, uint256 baseInRaw, uint256 feeInRaw, uint256 round);
    constructor(address[2] memory tokenAddresses,ScenarioOracle oracle_,ScenarioClock clock_,address feeAccount_,uint256 fee_) {
        require(feeAccount_!=address(0) && fee_<1e10 && tokenAddresses[0]!=tokenAddresses[1]);
        for(uint256 i;i<2;++i) {
            // Initial mock scope matches the 6/6-decimal pilot, explicitly rather than silently rescaling.
            require(IERC20Metadata(tokenAddresses[i]).decimals()==6,"mock uses 6 decimals");
            tokens[i]=IERC20(tokenAddresses[i]);
        }
        oracle=oracle_; clock=clock_; feeAccount=feeAccount_; feeRaw=fee_;
    }
    function quoteExactOut(uint8 i,uint256 amount) public view returns(uint256 base,uint256 fee) {
        require(i<2 && amount>0,"market input");
        uint256 q=oracle.readRound(clock.tick()).qWad;
        base=i==0 ? Math.mulDiv(amount,q,1e18,Math.Rounding.Ceil)
            : Math.mulDiv(amount,1e18,q,Math.Rounding.Ceil);
        fee=Math.mulDiv(base,feeRaw,1e10,Math.Rounding.Ceil);
    }
    function exchangeExactOut(uint8 i,uint256 amount,uint256 maxIn,address recipient)
        external nonReentrant returns(uint256 totalIn) {
        require(recipient!=address(0) && recipient!=address(this),"market recipient");
        (uint256 base,uint256 fee)=quoteExactOut(i,amount);
        totalIn=base+fee;
        require(totalIn<=maxIn,"outside maxIn");
        require(tokens[i].balanceOf(address(this))>=amount,"market inventory");
        tokens[1-i].safeTransferFrom(msg.sender,address(this),base);
        tokens[1-i].safeTransferFrom(msg.sender,feeAccount,fee);
        tokens[i].safeTransfer(recipient,amount);
        emit ExternalLeg(msg.sender,i,amount,base,fee,clock.tick());
    }
}
