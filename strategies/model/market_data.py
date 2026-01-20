"""
市场数据模型定义

包含单时间框架和多时间框架的市场数据结构定义
"""
from typing import Dict, List, Any, Optional, Union
from pydantic import BaseModel, Field, validator
import numpy as np


class MarketData(BaseModel):
    """
    单时间框架市场数据模型
    
    包含单个时间周期的OHLCV数据和技术指标
    """
    # 基础价格数据
    open: List[float] = Field(..., description="开盘价数组")
    high: List[float] = Field(..., description="最高价数组")
    low: List[float] = Field(..., description="最低价数组")
    close: List[float] = Field(..., description="收盘价数组")
    volume: List[float] = Field(default_factory=list, description="成交量数组")
    
    # 当前价格信息
    current_price: Optional[float] = Field(None, description="当前价格")
    timestamp: Optional[int] = Field(None, description="时间戳")
    
    # 技术指标（可选）
    indicators: Optional[Dict[str, Any]] = Field(default_factory=dict, description="技术指标数据")
    
    # 元数据
    symbol: Optional[str] = Field(None, description="交易对符号")
    timeframe: Optional[str] = Field(None, description="时间周期")
    
    @validator('open', 'high', 'low', 'close', 'volume')
    def validate_price_data(cls, v):
        """验证价格数据的有效性"""
        if not v:
            return v
        
        # 检查数据类型
        if not isinstance(v, list):
            raise ValueError("价格数据必须是列表类型")
        
        # 检查数据长度
        if len(v) == 0:
            raise ValueError("价格数据不能为空")
        
        # 检查数值有效性
        for price in v:
            if not isinstance(price, (int, float)):
                raise ValueError("价格数据必须为数值类型")
            if np.isnan(price) or np.isinf(price):
                raise ValueError("价格数据不能包含NaN或Inf值")
            if price <= 0:
                raise ValueError("价格数据必须大于0")
        
        return v
    
    @validator('current_price')
    def validate_current_price(cls, v):
        """验证当前价格"""
        if v is not None:
            if not isinstance(v, (int, float)):
                raise ValueError("当前价格必须为数值类型")
            if np.isnan(v) or np.isinf(v):
                raise ValueError("当前价格不能包含NaN或Inf值")
            if v <= 0:
                raise ValueError("当前价格必须大于0")
        return v
    
    @validator('timestamp')
    def validate_timestamp(cls, v):
        """验证时间戳"""
        if v is not None:
            if not isinstance(v, int):
                raise ValueError("时间戳必须为整数类型")
            if v <= 0:
                raise ValueError("时间戳必须大于0")
        return v
    
    def get_latest_price(self) -> float:
        """获取最新价格"""
        if self.current_price is not None:
            return self.current_price
        elif self.close:
            return self.close[-1]
        else:
            raise ValueError("无法获取价格数据")

    def get_latest_timestamp(self) -> int:
        """获取最新时间戳"""
        if self.timestamp is not None:
            return self.timestamp
        else:
            raise ValueError("无法获取时间戳数据")
    
    def get_data_length(self) -> int:
        """获取数据长度"""
        return len(self.close) if self.close else 0
    
    def is_valid_for_indicators(self, min_length: int = 50) -> bool:
        """检查数据是否足够计算技术指标"""
        return self.get_data_length() >= min_length
    
    class Config:
        """Pydantic配置"""
        arbitrary_types_allowed = True
        validate_assignment = True


# 类型别名，便于使用
TimeframeData = MarketData
