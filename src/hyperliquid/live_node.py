"""Hyperliquid LiveTradingNode builder.

Constructs a NautilusTrader ``LiveTradingNode`` pre-configured with
``HyperliquidDataClientConfig`` + ``HyperliquidExecClientConfig``.

The private key is **never** read from the config file; it must be set in the
environment variable named by ``live_crypto.json → hyperliquid → private_key_env``
(default ``HL_PRIVATE_KEY``).

Usage
-----
    node = build_live_node(live_cfg, strategies, store, executor)
    node.run()
"""
from __future__ import annotations

import logging
import os
from typing import Any

log = logging.getLogger(__name__)


def build_live_node(
    live_cfg:   dict,
    strategies: list,    # list[WFALiveCryptoStrategy]
    store,               # StateStore (kept for reference / future hooks)
    executor,            # TwapExecutor
) -> Any:
    """Build and return a NautilusTrader LiveTradingNode for Hyperliquid.

    Parameters
    ----------
    live_cfg   : parsed ``live_crypto.json``
    strategies : WFALiveCryptoStrategy instances already created
    store      : StateStore
    executor   : TwapExecutor

    Returns
    -------
    A configured ``LiveTradingNode`` ready for ``.run()``.
    """
    try:
        from nautilus_trader.live.node import TradingNode
        from nautilus_trader.live.config import TradingNodeConfig
        from nautilus_trader.adapters.hyperliquid.config import (
            HyperliquidDataClientConfig,
            HyperliquidExecClientConfig,
        )
        from nautilus_trader.adapters.hyperliquid.factories import (
            HyperliquidLiveDataClientFactory,
            HyperliquidLiveExecClientFactory,
        )
        from nautilus_trader.config import LoggingConfig, InstrumentProviderConfig
    except ImportError as exc:
        raise ImportError(
            "NautilusTrader with the Hyperliquid adapter is required "
            "for crypto live trading."
        ) from exc

    # Read from the "hyperliquid" key (matches live_crypto.json schema).
    hl_cfg  = live_cfg.get("hyperliquid", {})
    testnet = bool(hl_cfg.get("testnet", True))

    # Private key — environment variable only, never from disk.
    pk_env_var  = hl_cfg.get("private_key_env", "HL_PRIVATE_KEY")
    private_key = os.environ.get(pk_env_var, "")
    if not private_key:
        raise EnvironmentError(
            f"Environment variable {pk_env_var!r} is not set.  "
            "Set it to your Hyperliquid private key before starting the live node."
        )

    wallet_address = hl_cfg.get("wallet_address", "")
    if not wallet_address or wallet_address.startswith("0xYOUR"):
        log.warning(
            "live_crypto.json: wallet_address appears to be a placeholder (%r).  "
            "Update it before going live.",
            wallet_address,
        )

    instrument_provider_cfg = InstrumentProviderConfig(load_all=True)

    data_config = HyperliquidDataClientConfig(
        testnet             = testnet,
        instrument_provider = instrument_provider_cfg,
    )
    exec_config = HyperliquidExecClientConfig(
        private_key         = private_key,
        account_address     = wallet_address,
        testnet             = testnet,
        instrument_provider = instrument_provider_cfg,
    )

    node_config = TradingNodeConfig(
        logging      = LoggingConfig(log_level="INFO"),
        data_clients = {"HYPERLIQUID": data_config},
        exec_clients = {"HYPERLIQUID": exec_config},
    )

    node = TradingNode(config=node_config)
    node.add_data_client_factory("HYPERLIQUID", HyperliquidLiveDataClientFactory)
    node.add_exec_client_factory("HYPERLIQUID", HyperliquidLiveExecClientFactory)

    for strategy in strategies:
        node.trader.add_strategy(strategy)

    node.build()

    log.info(
        "Hyperliquid TradingNode built: testnet=%s  strategies=%d",
        testnet, len(strategies),
    )
    return node
