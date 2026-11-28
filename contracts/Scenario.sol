// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;
import {Math} from "@openzeppelin/contracts/utils/math/Math.sol";

contract ScenarioClock {
    address public immutable runner;
    uint256 public immutable tickSeconds;
    uint256 public tick;
    constructor(address runner_, uint256 step) { require(runner_ != address(0) && step > 0); runner=runner_; tickSeconds=step; }
    function advance() external { require(msg.sender==runner,"clock role"); ++tick; }
    function scenarioTimestamp() external view returns (uint256) { return tick*tickSeconds; }
}

contract ScenarioOracle {
    struct Round { uint256 priceCWad; uint256 priceTWad; uint256 qWad; bool exists; }
    address public immutable publisher;
    ScenarioClock public immutable clock;
    mapping(uint256 => Round) private rounds;
    uint256 public nextRound;
    event Published(uint256 indexed roundId, uint256 priceCWad, uint256 priceTWad, uint256 qWad);
    constructor(address publisher_, ScenarioClock clock_) { require(publisher_ != address(0)); publisher=publisher_; clock=clock_; }
    function publishRound(uint256 priceC, uint256 priceT) external {
        require(msg.sender==publisher,"oracle role");
        uint256 t=clock.tick();
        require(t==nextRound,"round sequence");
        require(priceC>=1e16 && priceC<=2e18 && priceT>=1e16 && priceT<=2e18,"price domain");
        uint256 q=Math.mulDiv(priceC,1e18,priceT);
        require(q>=1e16 && q<=2e18,"q domain");
        rounds[t]=Round(priceC,priceT,q,true);
        nextRound=t+1;
        emit Published(t,priceC,priceT,q);
    }
    function readRound(uint256 roundId) external view returns (Round memory r) {
        r=rounds[roundId]; require(r.exists,"missing round");
    }
}
