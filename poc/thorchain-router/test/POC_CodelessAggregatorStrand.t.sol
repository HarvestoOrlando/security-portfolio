// SPDX-License-Identifier: UNLICENSED
pragma solidity ^0.8.25;

import { Test, console2 } from "forge-std/Test.sol";

interface IRouter {
    function transferOutAndCall(
        address payable aggregator,
        address finalAsset,
        address to,
        uint256 amountOutMin,
        string calldata memo
    ) external payable;
}

// THORChain ETH Router v4.1 — codeless aggregator treated as a successful swap.
// transferOutAndCall does `aggregator.call{value}(...)`; against a codeless address this
// always returns success=true per EVM semantics, so the function's only fallback (send raw
// ETH to `to`) never fires. The function itself has zero access control. Fully self-testable
// with the researcher's own funds -- no victim required.
//
// 0xe93685f3bBA03016F02bD1828BaDD6195988D950 ("LayerZero Executor Ethereum") sits in
// THORChain's real aggregator whitelist (dex_mainnet_current.go) but is genuinely codeless
// (confirmed live via eth_getCode, re-verified 2026-12-14) -- LayerZero's Executor is an
// off-chain relayer role, not an on-chain contract. Disclosed to the THORChain security team
// 2026-08-28; no reply as of 2026-12-14.
contract POC_CodelessAggregatorStrand is Test {
    address constant ROUTER = 0xD37BbE5744D730a1d98d8DC97c42F0Ca46aD7146;
    address constant CODELESS_AGGREGATOR = 0xe93685f3bBA03016F02bD1828BaDD6195988D950;

    function setUp() public {
        vm.createSelectFork(vm.envString("ETH_RPC_URL"));
    }

    function test_ethStrandedAtCodelessAggregator() public {
        require(CODELESS_AGGREGATOR.code.length == 0, "aggregator is no longer codeless");

        address intendedRecipient = makeAddr("intendedRecipient");
        uint256 sent = 1 ether;
        vm.deal(address(this), sent);

        uint256 aggregatorBalBefore = CODELESS_AGGREGATOR.balance;

        IRouter(ROUTER).transferOutAndCall{value: sent}(
            payable(CODELESS_AGGREGATOR),
            address(0),
            intendedRecipient,
            0,
            "poc"
        );

        uint256 aggregatorBalAfter = CODELESS_AGGREGATOR.balance;
        uint256 recipientBal = intendedRecipient.balance;

        console2.log("ETH sent", sent);
        console2.log("aggregator balance before", aggregatorBalBefore);
        console2.log("aggregator balance after ", aggregatorBalAfter);
        console2.log("intended recipient received", recipientBal);

        assertEq(recipientBal, 0, "recipient should receive nothing");
        assertEq(aggregatorBalAfter - aggregatorBalBefore, sent, "full ETH should strand at the codeless address");
    }
}
