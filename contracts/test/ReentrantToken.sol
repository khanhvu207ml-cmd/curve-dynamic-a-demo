// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;
import {ERC20} from "@openzeppelin/contracts/token/ERC20/ERC20.sol";
import {IResearchPool} from "../interfaces/IResearchPool.sol";

/// Test-only hostile token for case B09. While armed, every balance movement that touches
/// the pool re-enters `swapExactIn`. In `catchReentry` mode the token records the revert
/// selector and lets the outer swap finish; otherwise the revert bubbles up so the whole
/// outer swap must fail atomically. Never used outside tests.
contract ReentrantToken is ERC20 {
    IResearchPool public target;
    bool public armed;
    bool public catchReentry;
    bool private inHook;
    uint256 public attempts;
    uint256 public reentrySucceeded;
    bytes4 public lastRevertSelector;

    constructor(uint256 supply, address owner) ERC20("Reentrant Mock", "RENT") { _mint(owner, supply); }
    function decimals() public pure override returns (uint8) { return 6; }

    function arm(IResearchPool pool, bool catchIt) external { target = pool; armed = true; catchReentry = catchIt; }
    function disarm() external { armed = false; }

    function _update(address from, address to, uint256 value) internal override {
        super._update(from, to, value);
        if (!armed || inHook || (from != address(target) && to != address(target))) return;
        inHook = true;
        ++attempts;
        if (catchReentry) {
            try target.swapExactIn(0, 1_000_000, 0, type(uint256).max, address(this)) {
                ++reentrySucceeded;
            } catch (bytes memory reason) {
                lastRevertSelector = reason.length >= 4 ? bytes4(reason) : bytes4(0);
            }
        } else {
            target.swapExactIn(0, 1_000_000, 0, type(uint256).max, address(this));
        }
        inHook = false;
    }
}
