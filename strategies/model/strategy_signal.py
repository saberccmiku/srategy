"""
策略信号对象模型

用于标准化策略的should_enter和should_exit返回值
"""

from enum import Enum
from typing import Dict, Any, Optional, Union
from dataclasses import dataclass, field
from datetime import datetime


class SignalType(Enum):
    """信号类型枚举"""
    ENTER = "ENTER"  # 开仓信号
    EXIT = "EXIT"    # 平仓信号


class SignalDirection(Enum):
    """信号方向枚举"""
    LONG = "LONG"        # 多头
    SHORT = "SHORT"      # 空头
    

class SignalSide(Enum):
    """买卖方向枚举"""
    BUY = "BUY"        # 多头
    SELL = "SELL"      # 空头    

class SignalReason(Enum):
    """信号原因枚举"""
    ENTER = "ENTER"  # 开仓信号
    EXIT = "EXIT"    # 平仓信号
    STOP_LOSS = "STOP_LOSS"  # 止损信号
    TAKE_PROFIT = "TAKE_PROFIT"  # 止盈信号
    PEAK_RETRACEMENT = "PEAK_RETRACEMENT"  # 峰值回调信号


@dataclass
class StrategySignal:
    """
    策略信号对象
    
    用于标准化策略的should_enter和should_exit返回值
    """
    
    # 基础信息
    signal_type: SignalType
    direction: SignalDirection
    signal_reason: SignalReason
    should_execute: bool = False
    side: SignalSide = None
    
    # 价格信息
    price: Optional[float] = None
    target_price: Optional[float] = None
    stop_loss_price: Optional[float] = None
    take_profit_price: Optional[float] = None
    
    # 信号详情
    reason: Optional[str] = None
    confidence: Optional[float] = None  # 信号置信度 0-1
    
    # 技术指标数据
    indicators: Dict[str, Any] = field(default_factory=dict)
    
    # 额外信息
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    # 时间戳
    timestamp: Optional[datetime] = None

    # 持续次数（按照每次循环时间次数计算的）
    duration_count: int = 0

    def __post_init__(self):
        """初始化后处理"""
        if self.timestamp is None:
            self.timestamp = datetime.now()
    
    @classmethod
    def create_enter_signal(cls, 
                           direction: Union[SignalDirection, str],
                           signal_reason: Union[SignalReason, str],
                           should_execute: bool = False,
                           price: Optional[float] = None,
                           reason: Optional[str] = None,
                           **kwargs) -> 'StrategySignal':
        """
        创建开仓信号
        
        Args:
            direction: 信号方向
            signal_reason: 信号原因
            should_execute: 是否应该执行
            price: 价格
            reason: 原因
            **kwargs: 其他参数
            
        Returns:
            StrategySignal: 开仓信号对象
        """
        if isinstance(direction, str):
            direction = SignalDirection(direction)
        if isinstance(signal_reason, str):
            signal_reason = SignalReason(signal_reason)
        return cls(
            signal_type=SignalType.ENTER,
            direction=direction,
            side=SignalSide.BUY if direction == SignalDirection.LONG else SignalSide.SELL,
            signal_reason=signal_reason,
            should_execute=should_execute,
            price=price,
            reason=reason,
            **kwargs
        )
    
    @classmethod
    def create_exit_signal(cls,
                          direction: Union[SignalDirection, str],
                          signal_reason: Union[SignalReason, str],
                          should_execute: bool = False,
                          price: Optional[float] = None,
                          reason: Optional[str] = None,
                          **kwargs) -> 'StrategySignal':
        """
        创建平仓信号
        
        Args:
            direction: 信号方向
            signal_reason: 信号原因
            should_execute: 是否应该执行
            price: 价格
            reason: 原因
            **kwargs: 其他参数
            
        Returns:
            StrategySignal: 平仓信号对象
        """
        if isinstance(direction, str):
            direction = SignalDirection(direction)
        if isinstance(signal_reason, str):
            signal_reason = SignalReason(signal_reason)
            
        return cls(
            signal_type=SignalType.EXIT,
            signal_reason=signal_reason,
            direction=direction,
            side=SignalSide.BUY if direction == SignalDirection.LONG else SignalSide.SELL,
            should_execute=should_execute,
            price=price,
            reason=reason,
            **kwargs
        )
    
    @classmethod
    def create_no_signal(cls) -> 'StrategySignal':
        """
        创建无信号对象
        
        Returns:
            StrategySignal: 无信号对象
        """
        return cls(
            signal_type=SignalType.ENTER,
            direction=SignalDirection.LONG,
            side=SignalSide.BUY,
            signal_reason=SignalReason.ENTER,
            should_execute=False,
            reason="无信号"
        )
    
    def to_dict(self) -> Dict[str, Any]:
        """
        转换为字典格式
        
        Returns:
            Dict[str, Any]: 字典格式的信号数据
        """
        return {
            'signal_type': self.signal_type.value,
            'direction': self.direction.value,
            'side': self.side.value,
            'signal_reason': self.signal_reason.value,
            'should_execute': self.should_execute,
            'price': self.price,
            'target_price': self.target_price,
            'stop_loss_price': self.stop_loss_price,
            'take_profit_price': self.take_profit_price,
            'reason': self.reason,
            'confidence': self.confidence,
            'indicators': self.indicators,
            'metadata': self.metadata,
            'duration_count': self.duration_count,
            'timestamp': self.timestamp.isoformat() if self.timestamp else None
        }
    
    def __str__(self) -> str:
        """字符串表示"""
        if not self.should_execute:
            return f"StrategySignal(无信号)"
        
        return (f"StrategySignal({self.signal_type.value}, {self.direction.value}, "
                f"价格={self.price}, 原因={self.reason})")
    
    def __repr__(self) -> str:
        """详细字符串表示"""
        return self.__str__()