"""
技术指标模型定义

包含时间框架和技术指标数据
"""
from typing import Optional, List, Dict
from pydantic import BaseModel, Field

class Result(BaseModel):
    """
    指标结果模型
    
    包含指标名和指标值
    """
    key: str = Field(..., description="指标名，例如：1h_rsi_9, 1h_dif_12, 1h_macd_9")
    value: Optional[float] = Field(None, description="指标值")

class BizResult(BaseModel):
    """
    业务结果模型
    
    包含所有指标的当前数据和上一数据
    """
    current: List[Result] = Field(default_factory=list, description="当前所有指标数据")
    prev: List[Result] = Field(default_factory=list, description="上一所有指标数据")
    
    def get_current(self, key: str) -> Optional[float]:
        """
        获取当前指标值
        
        Args:
            key: 指标键名，例如 "1h_rsi_9"
            
        Returns:
            指标值，如果不存在返回 None
        """
        for result in self.current:
            if result.key == key:
                return result.value
        return None
    
    def get_prev(self, key: str) -> Optional[float]:
        """
        获取上一指标值
        
        Args:
            key: 指标键名，例如 "1h_rsi_9"
            
        Returns:
            指标值，如果不存在返回 None
        """
        for result in self.prev:
            if result.key == key:
                return result.value
        return None
    
    def to_dict(self) -> Dict[str, Dict[str, Optional[float]]]:
        """
        转换为字典格式
        
        Returns:
            字典，格式为 {key: {"current": value, "prev": value}}
        """
        result_dict = {}
        # 收集所有唯一的 key
        all_keys = set()
        for r in self.current:
            all_keys.add(r.key)
        for r in self.prev:
            all_keys.add(r.key)
        
        # 构建字典
        for key in all_keys:
            result_dict[key] = {
                "current": self.get_current(key),
                "prev": self.get_prev(key)
            }
        
        return result_dict

