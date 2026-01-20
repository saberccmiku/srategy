"""
策略基类

所有交易策略必须继承此基类并实现相应方法。
"""

from abc import ABC, abstractmethod
from typing import List, Optional
from app.models.position import Position
from app.engine.strategies.model.strategy_signal import StrategySignal
from app.engine.strategies.model.market_data import MarketData


class BaseStrategy(ABC):
    """
    交易策略基类
    
    所有策略必须继承此类并实现相应方法

    策略里面指标值字段的命名规则：时间框架 + Indicator的字段名
    - 如果字段是集合（列表），用对应的数值，例如：1h_rsi_9, 1h_ema_9
    - 如果字段是对象，用对象名加对象里面的具体字段名，例如：1h_macd_dif, 1h_macd_macd, 1h_kdj_slowk, 1h_kdj_slowd
    - 命名方法统一使用 Indicator 类的静态方法：get_indicator_key
    """
    
    def __init__(self, **kwargs):
        """
        初始化策略
        
        Args:
            **kwargs: 策略参数
        """
        self.params = kwargs
        self.name = self.__class__.__name__
        self.intervals = kwargs.get('intervals', None)  
        self.id = kwargs.get('id', None)

    @abstractmethod
    def _should_impl(self, symbol: str, market_datas: List[MarketData], position_data: Optional[Position] = None) -> StrategySignal:
        """
        具体策略的信号检查实现（通用方法，由子类可选实现）
        
        Args:
            symbol: 交易对符号
            market_datas: 市场数据列表
            position_data: 当前持仓信息（可选，平仓时需要，开仓时通常为None）
            
        Returns:
            StrategySignal: 信号对象
        """
        return StrategySignal.create_no_signal()
    

    def get_required_timeframes(self) -> List[str]:
        """
        返回该策略所需的额外K线周期列表（如需要 '15m' 与 '1h' 同时判断）。
        缺省返回空列表，表示仅使用主周期。
        """
        if self.intervals:
            return [tf.strip() for tf in self.intervals.split(',')]
        return []
    
    def validate_market_data_timeframes(self, market_datas: List[MarketData]) -> bool:
        """
        验证市场数据列表中的时间周期是否覆盖了策略所需的时间周期
        
        Args:
            market_datas: 市场数据列表
            
        Returns:
            bool: 是否覆盖了所有必需的时间周期
        """
        if not market_datas:
            return False
        
        # 获取策略所需的时间周期
        required_timeframes = self.get_required_timeframes()
        if not required_timeframes:
            return True  # 如果没有要求，则认为满足
        
        # 获取市场数据中的时间周期
        available_timeframes = [data.timeframe for data in market_datas if data.timeframe]
        
        # 检查是否覆盖了所有必需的时间周期
        missing_timeframes = [tf for tf in required_timeframes if tf not in available_timeframes]
        
        if missing_timeframes:
            from loguru import logger
            logger.warning(f"策略 {self.name} 缺少必需的时间周期: {missing_timeframes}")
            return False
        
        return True

    
    def __str__(self) -> str:
        """
        返回策略的字符串表示
        """
        return f"{self.name} - Params: {self.params}" 