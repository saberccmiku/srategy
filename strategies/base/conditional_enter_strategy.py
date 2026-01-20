"""
条件开仓策略基类

基于条件表达式的开仓策略基类
必须提供params参数对象
"""
from typing import List, Optional, override
from .conditional_strategy import ConditionalStrategy
from app.engine.strategies.model.market_data import MarketData
from app.engine.strategies.model.strategy_signal import StrategySignal, SignalType, SignalDirection
from app.engine.strategies.model.params import Params
from app.models.position import Position


class ConditionalEnterStrategy(ConditionalStrategy):
    """
    条件开仓策略基类
    
    基于条件表达式的开仓策略基类
    所有使用条件表达式的开仓策略应该继承此类
    
    必须在初始化时提供params参数对象
    """

    def __init__(self, params: Params, **kwargs):
        """
        初始化策略
        
        Args:
            params: 策略参数对象
            **kwargs: 其他策略参数
        """
        super().__init__(**kwargs)
        self.params = params

    @override
    def _should_impl(self, symbol: str, market_datas: List[MarketData], position_data: Optional[Position] = None) -> StrategySignal:
        """
        判断是否应该进入市场（开仓）
        
        Args:
            symbol: 交易对符号
            market_datas: 市场数据列表
            position_data: 当前持仓信息（可选，开仓时通常为None）
        """
        if not hasattr(self, 'params') or self.params is None:
            raise ValueError("策略未初始化params参数")
        
        # 检查做多条件
        long_signal = self.check_conditions_from_params(
            market_datas=market_datas,
            params=self.params,
            signal_type=SignalType.ENTER,
            direction=SignalDirection.LONG,
            position_data=position_data,
            symbol=symbol
        )
        if long_signal.should_execute:
            return long_signal
        
        # 检查做空条件
        short_signal = self.check_conditions_from_params(
            market_datas=market_datas,
            params=self.params,
            signal_type=SignalType.ENTER,
            direction=SignalDirection.SHORT,
            position_data=position_data,
            symbol=symbol
        )
        if short_signal.should_execute:
            return short_signal
        
        return StrategySignal.create_no_signal()

