// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;
import {Math} from "@openzeppelin/contracts/utils/math/Math.sol";

library ResearchMath {
    uint256 internal constant WAD = 1e18;
    uint256 internal constant F = 1e10;
    uint256 internal constant MAX_NORM = 1e27;
    error MathDomain();
    error NonConvergence();

    function getD(uint256 x, uint256 y, uint256 a) internal pure returns (uint256 d) {
        if (x == 0 || y == 0 || x > MAX_NORM || y > MAX_NORM || a < WAD || a > 10000*WAD)
            revert MathDomain();
        uint256 s = x+y;
        d = s;
        uint256 ann = 4*a;
        for (uint256 k; k < 255; ++k) {
            uint256 dp = Math.mulDiv(d, d, 2*x);
            dp = Math.mulDiv(dp, d, 2*y);
            uint256 prev = d;
            d = Math.mulDiv(Math.mulDiv(ann, s, WAD)+2*dp, d,
                Math.mulDiv(ann-WAD, d, WAD)+3*dp);
            if (d > prev ? d-prev <= 1 : prev-d <= 1) return d;
        }
        revert NonConvergence();
    }

    function getY(uint256 xNew, uint256 d, uint256 a) internal pure returns (uint256 y) {
        uint256 ann = 4*a;
        uint256 c = Math.mulDiv(d, d, 2*xNew);
        c = Math.mulDiv(c, d*WAD, 2*ann);
        uint256 b = xNew+Math.mulDiv(d, WAD, ann);
        y = d;
        for (uint256 k; k < 255; ++k) {
            uint256 prev = y;
            y = (y*y+c)/(2*y+b-d);
            if (y > prev ? y-prev <= 1 : prev-y <= 1) return y;
        }
        revert NonConvergence();
    }

    function dynamicFee(uint256 x, uint256 y, uint256 base, uint256 mult)
        internal pure returns (uint256) {
        if (mult <= F) return base;
        uint256 ratio = Math.mulDiv(4*x, y*F, (x+y)*(x+y));
        return Math.mulDiv(mult, base, Math.mulDiv(mult-F, ratio, F)+F);
    }

    // Fixed, mirrored rounding pipeline. e^-z by range reduction, Taylor e^r,
    // reciprocal then repeated squaring. 42 WAD is below 1 WAD-ulp of e^-z.
    function expNegWad(uint256 z) internal pure returns (uint256 result) {
        if (z > 80*WAD) revert MathDomain();
        if (z >= 42*WAD) return 0;
        uint256 halves;
        while (z > WAD/8) { z /= 2; ++halves; }
        uint256 term = WAD;
        uint256 total = WAD;
        for (uint256 k = 1; k <= 24; ++k) {
            term = Math.mulDiv(term, z, WAD*k);
            total += term;
        }
        result = WAD*WAD/total;
        for (uint256 k; k < halves; ++k) result = Math.mulDiv(result, result, WAD);
    }
}

contract MathHarness {
    function getD(uint256 x, uint256 y, uint256 a) external pure returns (uint256) {
        return ResearchMath.getD(x,y,a);
    }
    function expNegWad(uint256 z) external pure returns (uint256) {
        return ResearchMath.expNegWad(z);
    }
}
