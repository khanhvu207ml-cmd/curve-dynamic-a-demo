// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;
import {Math} from "@openzeppelin/contracts/utils/math/Math.sol";
import {ResearchMath} from "./ResearchMath.sol";
import {IResearchPool} from "./interfaces/IResearchPool.sol";
import {ScenarioClock,ScenarioOracle} from "./Scenario.sol";

contract DynamicAController {
    struct Config {
        uint256 a0; uint256 amin; uint256 on; uint256 off; uint256 lambdaWad;
        uint256 upPerHourWad; uint256 downPerHourWad;
        uint256 delay; uint256 confirmations; uint256 startTick; bool guard;
        // Research intervention for the hold branch, declared at deployment (0 = disabled).
        uint256 holdTicks;
    }
    Config public config;
    IResearchPool public immutable pool;
    ScenarioOracle public immutable oracle;
    ScenarioClock public immutable clock;
    address public immutable keeper;
    uint256 public nextTick;
    bool public stress;
    uint256 public count;
    bool public holdUsed;
    uint256 public holdStart;
    uint256 public holdUntil;
    event PolicyUpdated(uint256 indexed tick, uint256 indexed observedRound, uint256 qObservedWad,
        uint256 eWad, bool stressBefore, uint256 countBefore, bool stress, uint256 count,
        uint256 aBefore, uint256 aTarget, uint256 aAfter);
    event HoldStarted(uint256 indexed startTick, uint256 untilTick, uint256 heldAWad);

    constructor(IResearchPool pool_, ScenarioOracle oracle_, ScenarioClock clock_, address keeper_, Config memory c) {
        require(keeper_ != address(0) && c.amin>=1e18 && c.a0>=c.amin && c.a0<=10000e18
            && c.off>0 && c.off<c.on && c.on<1e18 && c.lambdaWad<=80e18
            && c.upPerHourWad>0 && c.downPerHourWad>0 && c.confirmations>0
            && c.startTick>=c.delay,"controller config");
        pool=pool_; oracle=oracle_; clock=clock_; keeper=keeper_; config=c; nextTick=c.startTick;
    }
    /// Freeze A for ticks [nextTick, nextTick + holdTicks] (inclusive), once. The state machine
    /// keeps running; only the A written to the pool is held. No reserve or swap is touched.
    function beginHold() external {
        require(msg.sender==keeper,"keeper role");
        require(config.holdTicks>0 && !holdUsed,"hold unavailable");
        holdUsed=true;
        holdStart=nextTick;
        holdUntil=nextTick+config.holdTicks;
        (,,,uint256 a)=pool.getPoolState();
        emit HoldStarted(holdStart,holdUntil,a);
    }

    function updatePolicy(uint256 expectedTick) external {
        require(msg.sender==keeper,"keeper role");
        require(expectedTick==nextTick && clock.tick()==expectedTick,"policy tick");
        oracle.readRound(expectedTick); // publication must precede policy, even for a lagged observation
        Config memory c=config;
        uint256 round=expectedTick-c.delay;
        uint256 q=oracle.readRound(round).qWad;
        uint256 e=q>=1e18 ? q-1e18 : 1e18-q;
        bool beforeStress=stress;
        uint256 beforeCount=count;
        if (!stress) { count=0; if(e>c.on) stress=true; }
        else if(e<=c.off) { ++count; if(count>=c.confirmations) {stress=false; count=0;} }
        else count=0;
        uint256 excess=e>c.off ? e-c.off : 0;
        uint256 stressA=Math.max(c.amin,Math.mulDiv(c.a0,ResearchMath.expNegWad(Math.mulDiv(c.lambdaWad,excess,1e18)),1e18));
        uint256 target=stress ? stressA : c.a0;
        (,,,uint256 beforeA)=pool.getPoolState();
        uint256 afterA=beforeA;
        uint256 secondsPerTick=clock.tickSeconds();
        if(target<beforeA) afterA=beforeA-Math.min(beforeA-target,Math.mulDiv(c.downPerHourWad,secondsPerTick,3600));
        else if(target>beforeA && !stress && (!c.guard || e<=c.off))
            afterA=beforeA+Math.min(target-beforeA,Math.mulDiv(c.upPerHourWad,secondsPerTick,3600));
        if(holdUsed && expectedTick>=holdStart && expectedTick<=holdUntil) afterA=beforeA;
        nextTick=expectedTick+1;
        pool.setAFromController(afterA);
        emit PolicyUpdated(expectedTick,round,q,e,beforeStress,beforeCount,stress,count,beforeA,target,afterA);
    }
}
