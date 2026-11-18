from trader.strategies.base import Signal, SignalAction, Strategy
from trader.strategies.bollinger_revert import BollingerReversion
from trader.strategies.buy_and_hold import BuyAndHold
from trader.strategies.donchian_breakout import DonchianBreakout
from trader.strategies.momentum_ranking import MomentumRanking
from trader.strategies.rsi_mean_revert import RSIMeanReversion
from trader.strategies.sma_crossover import SMACrossover

__all__ = [
    "Signal", "SignalAction", "Strategy",
    "SMACrossover", "RSIMeanReversion", "DonchianBreakout",
    "BollingerReversion", "MomentumRanking", "BuyAndHold",
]

STRATEGY_REGISTRY: dict[str, type[Strategy]] = {
    "sma": SMACrossover,
    "rsi": RSIMeanReversion,
    "donchian": DonchianBreakout,
    "bollinger": BollingerReversion,
    "momentum": MomentumRanking,
    "hold": BuyAndHold,
}


def get_strategy(name: str, **kwargs) -> Strategy:
    name = name.lower()
    if name not in STRATEGY_REGISTRY:
        raise ValueError(
            f"Unknown strategy: {name!r}. Choices: {sorted(STRATEGY_REGISTRY)}"
        )
    return STRATEGY_REGISTRY[name](**kwargs)


def list_strategies() -> list[str]:
    return sorted(STRATEGY_REGISTRY)
