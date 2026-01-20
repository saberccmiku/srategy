"""
开仓策略基类

专门用于开仓的策略基类
"""
from .base_strategy import BaseStrategy
from typing import List, Optional
from app.engine.strategies.model.market_data import MarketData
from app.engine.strategies.model.strategy_signal import StrategySignal
from app.models.position import Position

class EnterStrategy(BaseStrategy):
    """
    开仓策略基类
    
    专门用于处理开仓逻辑的策略基类
    所有开仓策略应该继承此类
    """

    def _should_impl(self, symbol: str, market_datas: List[MarketData], position_data: Optional[Position] = None) -> StrategySignal:
        """
        判断是否应该进入市场（开仓）
        
        Args:
            symbol: 交易对符号
            market_datas: 市场数据列表
            position_data: 当前持仓信息（可选，开仓时通常为None）
            
        Returns:
            StrategySignal: 开仓信号对象
        """
        return super()._should_impl(symbol=symbol, market_datas=market_datas, position_data=position_data)
