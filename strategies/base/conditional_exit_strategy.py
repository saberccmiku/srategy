"""
条件平仓策略基类

基于条件表达式的平仓策略基类
必须提供params参数对象
"""
from typing import List, Optional, override
from .conditional_strategy import ConditionalStrategy
from app.engine.strategies.model.market_data import MarketData
from app.models.position import Position
from app.engine.strategies.model.strategy_signal import StrategySignal, SignalType, SignalDirection
from app.engine.strategies.model.params import Params


class ConditionalExitStrategy(ConditionalStrategy):
    """
    条件平仓策略基类
    
    基于条件表达式的平仓策略基类
    所有使用条件表达式的平仓策略应该继承此类
    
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
        判断是否应该退出市场（平仓）
        
        Args:
            symbol: 交易对符号
            market_datas: 市场数据列表
            position_data: 当前持仓信息（可选，但平仓时通常需要）
        """
        if not hasattr(self, 'params') or self.params is None:
            raise ValueError("策略未初始化params参数")
        
        if position_data is None:
            return StrategySignal.create_no_signal()
        
        # 根据持仓方向确定要检查的方向
        position_direction = position_data.direction if hasattr(position_data, 'direction') else None
        if not position_direction:
            return StrategySignal.create_no_signal()
        
        direction = SignalDirection.LONG if position_direction == "LONG" else SignalDirection.SHORT
        
        # 检查平仓条件
        return self.check_conditions_from_params(
            market_datas=market_datas,
            params=self.params,
            signal_type=SignalType.EXIT,
            direction=direction,
            position_data=position_data,
            symbol=symbol
        )