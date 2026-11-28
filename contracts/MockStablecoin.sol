// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;
import {ERC20} from "@openzeppelin/contracts/token/ERC20/ERC20.sol";

contract MockStablecoin is ERC20 {
    uint8 private immutable _decimals;
    constructor(string memory name_, string memory symbol_, uint8 decimals_, uint256 supply, address owner)
        ERC20(name_, symbol_) {
        require(decimals_ <= 18 && owner != address(0), "token config");
        _decimals = decimals_;
        _mint(owner, supply);
    }
    function decimals() public view override returns (uint8) { return _decimals; }
}
