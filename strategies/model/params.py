"""
策略参数配置模型定义

用于解析和验证从数据库加载的策略配置参数
支持两种策略类型：
1. mode=0: Impl策略（从impl目录加载）
2. mode=1: 条件策略（动态创建）
"""
from typing import List, Optional
from pydantic import BaseModel, Field
from app.engine.strategies.model.strategy_signal import SignalDirection


class MACD(BaseModel):
    """
    MACD指标对象
    
    包含短周期（DIF）、长周期（DEA）和移动平均线
    """
    dif: Optional[float] = Field(None, description="短周期（DIF）")
    dea: Optional[float] = Field(None, description="长周期（DEA）")
    macd: Optional[float] = Field(None, description="移动平均线")

class KDJ(BaseModel):
    """
    KDJ指标对象
    
    包含计算周期、移动平均周期1和移动平均周期2，计算公式：J = 3*K - 2*D
    """
    rsv: Optional[float] = Field(None, description="计算周期 - RSV值的计算周期")
    k: Optional[float] = Field(None, description="移动平均周期1 - K值的移动平均周期")
    d: Optional[float] = Field(None, description="移动平均周期2 - D值的移动平均周期")
    j: Optional[float] = Field(None, description="J值，计算公式：J = 3*K - 2*D")


class StochRSI(BaseModel):
    """
    StochRSI指标对象
    
    随机相对强弱指标，通过对RSI值应用Stochastic计算得出
    包含RSI计算周期、随机指标周期、K值和D值平滑周期，以及计算结果值
    """
    rsi: Optional[float] = Field(None, description="RSI计算周期，例如：14")
    stoch: Optional[float] = Field(None, description="随机指标周期，例如：14")
    k: Optional[float] = Field(None, description="K值平滑周期，例如：3")
    d: Optional[float] = Field(None, description="D值平滑周期，例如：3")
    stochrsi: Optional[float] = Field(None, description="StochRSI值（计算结果）")
    ma: Optional[float] = Field(None, description="MAStochRSI值（StochRSI的移动平均，计算结果）")


class Indicator(BaseModel):
    """
    技术指标模型
    
    包含时间框架和各类技术指标数据
    可用于：
    1. 配置场景：声明策略需要的指标（字段不为None表示需要该指标）
    2. 结果场景：存储计算后的指标数据
    """
    timeframe: str = Field(..., description="时间框架，例如：15m, 30m, 1h")
    macd: Optional[MACD] = Field(None, description="MACD指标对象（计算结果）或需要MACD指标（配置场景，设为MACD()表示需要）")
    rsi: Optional[List[float]] = Field(None, description="RSI指标数组（计算结果）或需要RSI指标（配置场景，设为[]表示需要）")
    ema: Optional[List[float]] = Field(None, description="EMA指标数组（计算结果）或需要EMA指标（配置场景，设为[]表示需要）")
    kdj: Optional[KDJ] = Field(None, description="KDJ指标对象（计算结果）或需要KDJ指标（配置场景，设为KDJ()表示需要）")
    stochrsi: Optional[StochRSI] = Field(None, description="StochRSI指标对象（计算结果）或需要StochRSI指标（配置场景，设为StochRSI()表示需要）")
    
    @staticmethod
    def get_indicator_key(timeframe: str, indicator_type: str, field_or_period) -> str:
        """
        通用方法：获取指标键名
        
        Args:
            timeframe: 时间框架，例如 "1h", "30m", "15m"
            indicator_type: 指标类型，例如 "rsi", "ema", "macd", "kdj", "stochrsi"
            field_or_period: 字段名（对象类型）或周期值（列表类型）
                - 对于列表类型（rsi, ema）：传入周期值（float/int）
                - 对于对象类型（macd, kdj, stochrsi）：传入字段名（str）
            
        Returns:
            键名，格式：时间框架_指标类型_字段名或值
            示例：
                - get_indicator_key("1h", "rsi", 9) -> "1h_rsi_9"
                - get_indicator_key("1h", "ema", 9) -> "1h_ema_9"
                - get_indicator_key("1h", "macd", "dif") -> "1h_macd_dif"
                - get_indicator_key("1h", "kdj", "k") -> "1h_kdj_k"
                - get_indicator_key("1h", "stochrsi", "stochrsi") -> "1h_stochrsi_stochrsi"
                - get_indicator_key("1h", "stochrsi", "ma") -> "1h_stochrsi_ma"
        """
        if isinstance(field_or_period, (int, float)):
            # 列表类型指标（rsi, ema）：使用周期值
            return f"{timeframe}_{indicator_type}_{int(field_or_period)}"
        else:
            # 对象类型指标（macd, kdj, stochrsi）：使用字段名
            return f"{timeframe}_{indicator_type}_{field_or_period}"


class CalculateIndicator(BaseModel):    
    """
    计算指标结果模型
    
    包含当前和上一个指标对象
    """
    current: Optional[Indicator] = Field(None, description="当前指标对象")
    previous: Optional[Indicator] = Field(None, description="上一个指标对象")

class Condition(BaseModel):
    """
    条件配置
    
    包含条件名称和条件表达式
    """
    name: str = Field(..., description="条件名称，例如：'条件1'")
    condition: str = Field(..., description="条件表达式，例如：'(current(60m_ema_9) > prev(60m_ema_9) ...)'")
    direction: Optional[SignalDirection] = Field(None, description="信号方向，例如：LONG 或 SHORT")
    
    @property
    def expression(self) -> str:
        """
        向后兼容属性：返回condition字段的值
        用于兼容需要expression字段的代码
        """
        return self.condition

class Connector(BaseModel):
    """
    条件配置
    
    包含条件名称和条件表达式
    """
    connector: str = Field(..., description="条件名称，例如：'条件1'")
    conditions: List[Condition] = Field(..., description="条件列表，例如：[Condition(name='条件1', condition='(current(60m_ema_9) > prev(60m_ema_9) ...)'), Condition(name='条件2', condition='(current(30m_ema_9) > prev(30m_ema_9) ...)')]")


class Timeframe(BaseModel):
    """
    时间框架配置
    
    包含时间框架名称和时间框架代码
    """
    name: str = Field(..., description="时间框架名称，例如：'60m', '30m', '15m'")
    indicator: Indicator = Field(..., description="时间框架代码，例如：'60m_ema_9'")
    long: Optional[Connector] = Field(None, description="做多条件")
    short:Optional[Connector] = Field(None, description="做空条件")


class Params(BaseModel):
    """
    条件策略参数配置
    
    用于解析条件策略的完整配置
    包含时间框架连接符、时间框架列表和策略名称
    
    注意：
    - mode=0 (Impl策略): 需要code字段用于加载策略类
    - mode=1 (条件策略): 不需要code字段，通过条件配置动态创建
    """
    connector: str = Field(..., description="时间框架连接符，例如：'60m and 30m and 15m'")
    timeframes: List[Timeframe] = Field(..., description="时间框架配置列表")
    code: Optional[str] = Field(None, description="条件代码，例如：'exit_ema_multi_timeframe_strategy'。mode=0时必需，mode=1时不需要")
    name: str = Field(..., description="策略名称，例如：'EMA多周期策略5.8版本'")




    
