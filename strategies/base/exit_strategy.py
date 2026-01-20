"""
平仓策略基类

专门用于平仓的策略基类
"""
from .base_strategy import BaseStrategy

from typing import List, Optional, override
from app.engine.strategies.model.market_data import MarketData
from app.engine.strategies.model.strategy_signal import StrategySignal
from app.models.position import Position


class ExitStrategy(BaseStrategy):
    """
    平仓策略基类
    
    专门用于处理平仓逻辑的策略基类
    所有平仓策略应该继承此类
    """

    @override
    def _should_impl(self, symbol: str, market_datas: List[MarketData], position_data: Optional[Position] = None) -> StrategySignal:
        """
        判断是否应该退出市场（平仓）
        Args:
            symbol: 交易对符号
            market_datas: 市场数据列表
            position_data: 当前持仓信息（可选，但平仓时通常需要）
        """
        # 否则调用具体策略的实现
        return super()._should_impl(symbol=symbol, market_datas=market_datas, position_data=position_data)