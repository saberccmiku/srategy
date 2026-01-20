"""
双叉平仓策略1.0

配合双叉开仓策略使用，包含2个平仓条件：

条件1: 最大亏损10%平仓
条件2: 根据双叉开仓策略的参数配置，当EMA10、DIF值、K值三条参数都反转时自动平仓
"""

from typing import List, Optional, override
import numpy as np
import talib
from app.engine.strategies.base.exit_strategy import ExitStrategy
from app.engine.strategies.model.market_data import MarketData
from app.engine.strategies.model.strategy_signal import StrategySignal, SignalDirection, SignalReason
from app.models.position import Position
from loguru import logger


class DoubleCrossExitStrategyV1(ExitStrategy):
    """双叉平仓策略1.0"""
    
    def __init__(self, **kwargs):
        """
        初始化策略
        
        Args:
            **kwargs: 策略参数
                - max_loss_percent: 最大亏损百分比，默认5%
                - ema10: EMA10周期，默认10
                - ema20: EMA20周期，默认20
                - macd_fast: MACD快线周期，默认12
                - macd_slow: MACD慢线周期，默认21（与开仓策略保持一致）
                - macd_signal: MACD信号线周期，默认9
                - kdj_period: KDJ周期，默认18（与开仓策略保持一致）
                - kdj_k_period: KDJ K值周期，默认3
                - kdj_d_period: KDJ D值周期，默认3
        """
        super().__init__(**kwargs)
        self.name = "双叉平仓策略1.0"
        
        # 参数设置
        self.max_loss_percent = kwargs.get('max_loss_percent', 0.05)  #5%
        
        # 指标参数
        self.ema_period_10 = kwargs.get('ema10', 10)
        self.ema_period_20 = kwargs.get('ema20', 20)
        self.macd_fast = kwargs.get('macd_fast', 12)
        self.macd_slow = kwargs.get('macd_slow', 21)  
        self.macd_signal = kwargs.get('macd_signal', 9)
        self.kdj_period = kwargs.get('kdj_period', 18)  
        self.kdj_k_period = kwargs.get('kdj_k_period', 3)
        self.kdj_d_period = kwargs.get('kdj_d_period', 3)
    
    @override
    def _should_impl(self, symbol: str, market_datas: List[MarketData], position_data: Optional[Position] = None) -> StrategySignal:
        """
        判断是否应该退出市场（平仓）
        
        Args:
            symbol: 交易对符号
            market_datas: 市场数据列表
            position_data: 当前持仓信息
            
        Returns:
            StrategySignal: 平仓信号对象
        """
        if not position_data or not market_datas:
            return StrategySignal.create_no_signal()
        
        # 获取15分钟K线数据
        market_data_15m = None
        for md in market_datas:
            if md.timeframe == "15m":
                market_data_15m = md
                break
        
        if not market_data_15m:
            logger.warning(f"双叉平仓策略1.0 - 缺少15分钟K线数据: {symbol}")
            return StrategySignal.create_no_signal()
        
        # 检查数据长度
        if not market_data_15m.is_valid_for_indicators(min_length=50):
            logger.warning(f"双叉平仓策略1.0 - 15分钟K线数据不足: {symbol}")
            return StrategySignal.create_no_signal()
        
        # 获取当前价格
        current_price = market_data_15m.get_latest_price()
        
        # 计算当前盈亏
        pnl_amount, pnl_percent = self._calculate_pnl(position_data, current_price)
        
        # 构建条件详情（无论是否触发都需要）
        conditions_detail = []
        
        # 条件1: 最大亏损5%平仓
        condition1_passed = pnl_percent <= -self.max_loss_percent
        conditions_detail.append({
            "name": "条件1: 最大亏损平仓",
            "expression": f"盈亏百分比 {pnl_percent:.2%} <= 阈值 {self.max_loss_percent:.2%}",
            "expression_raw": f"pnl_percent <= -{self.max_loss_percent}",
            "passed": condition1_passed,
            "rows": [
                {
                    "leftObject": "当前盈亏百分比",
                    "leftValue": round(pnl_percent * 100, 2),
                    "operator": "<=",
                    "operatorDisplay": "小于等于",
                    "rightObject": f"止损阈值(-{self.max_loss_percent * 100:.2f}%)",
                    "rightValue": round(-self.max_loss_percent * 100, 2),
                    "rightType": "fixed",
                    "passed": condition1_passed
                }
            ]
        })
        
        # 条件2: EMA10、DIF值、K值三条参数都反转时自动平仓
        condition2_passed = False
        reversal_count = 0
        reversal_details = []
        indicators = None
        
        try:
            indicators = self._calculate_indicators(market_data_15m)
            if self._validate_indicators(indicators):
                condition2_result = self._check_indicator_reversal_status(
                    position_data, indicators
                )
                condition2_passed = condition2_result['reversal_count'] == 3
                reversal_count = condition2_result['reversal_count']
                reversal_details = condition2_result['reversal_details']
                
                # 添加条件2的详情
                all_indicators = [
                    {"name": "EMA10", "current": indicators['ema10_current'], "prev": indicators['ema10_prev'], "reversed": "EMA10" in reversal_details},
                    {"name": "DIF", "current": indicators['dif_current'], "prev": indicators['dif_prev'], "reversed": "DIF" in reversal_details},
                    {"name": "K值", "current": indicators['k_current'], "prev": indicators['k_prev'], "reversed": "K值" in reversal_details}
                ]
                
                for indicator in all_indicators:
                    # 根据持仓方向确定比较运算符
                    is_long = position_data.direction == SignalDirection.LONG.value
                    if is_long:
                        # 多头：反转是当前值 < 前值
                        operator = "<"
                        operator_display = "小于"
                    else:
                        # 空头：反转是当前值 > 前值
                        operator = ">"
                        operator_display = "大于"
                    
                    conditions_detail.append({
                        "name": f"{indicator['name']}反转",
                        "expression": f"{indicator['name']} 当前值 {indicator['current']:.4f} vs 前值 {indicator['prev']:.4f}",
                        "expression_raw": f"{indicator['name']}_reversal",
                        "passed": indicator['reversed'],
                        "rows": [
                            {
                                "leftObject": f"现{indicator['name']}",
                                "leftValue": round(indicator['current'], 4) if indicator['current'] is not None else None,
                                "operator": operator,
                                "operatorDisplay": operator_display,
                                "rightObject": f"前{indicator['name']}",
                                "rightValue": round(indicator['prev'], 4) if indicator['prev'] is not None else None,
                                "rightType": "indicator",
                                "passed": indicator['reversed']
                            }
                        ]
                    })
        except Exception as e:
            logger.error(f"双叉平仓策略1.0 - 检查指标反转失败: {symbol}, 错误: {str(e)}")
        
        # 构建timeframes详情
        timeframes_detail = [{
            "name": "15m",
            "conditions": conditions_detail,
            "connector": "or",  # 条件1或条件2任意满足即可
            "timeframe_passed": condition1_passed or condition2_passed
        }]
        
        # 判断是否应该执行平仓
        should_execute = condition1_passed or condition2_passed
        
        # 确定信号原因和描述
        if condition1_passed:
            signal_reason = SignalReason.STOP_LOSS
            reason = f"双叉平仓策略1.0-条件1: 最大亏损{pnl_percent:.2%}达到阈值{self.max_loss_percent:.2%}"
            condition = '条件1'
        elif condition2_passed:
            signal_reason = SignalReason.EXIT
            reason = f"双叉平仓策略1.0-条件2: {len(reversal_details)}条指标反转 ({', '.join(reversal_details)})"
            condition = '条件2'
        else:
            signal_reason = SignalReason.EXIT
            reason = f"双叉平仓策略1.0: 条件未满足"
            condition = None
        
        # 构建metadata
        metadata = {
            'strategy': 'double_cross_exit_v1',
            'pnl_percent': pnl_percent,
            'pnl_amount': pnl_amount,
            'timeframes': timeframes_detail,
            'params_connector': 'or',
            'overall_passed': should_execute
        }
        
        if condition:
            metadata['condition'] = condition
        
        if condition2_passed and indicators:
            metadata.update({
                'reversal_count': reversal_count,
                'reversal_indicators': reversal_details,
                'ema10_current': indicators.get('ema10_current'),
                'ema10_prev': indicators.get('ema10_prev'),
                'dif_current': indicators.get('dif_current'),
                'dif_prev': indicators.get('dif_prev'),
                'k_current': indicators.get('k_current'),
                'k_prev': indicators.get('k_prev')
            })
        
        return StrategySignal.create_exit_signal(
            direction=SignalDirection.LONG if position_data.direction == SignalDirection.LONG.value else SignalDirection.SHORT,
            signal_reason=signal_reason,
            should_execute=should_execute,
            price=current_price,
            reason=reason,
            metadata=metadata
        )
    
    def _calculate_pnl(self, position_data: Position, current_price: float) -> tuple[float, float]:
        """
        计算盈亏金额和百分比
        
        Args:
            position_data: 持仓数据
            current_price: 当前价格
            
        Returns:
            tuple[float, float]: (盈亏金额, 盈亏百分比)
        """
        entry_price = float(position_data.entry_price)
        
        if position_data.direction == SignalDirection.LONG.value:
            # 多头持仓：盈亏金额 = (现价 - 开仓价) × 持仓数量
            pnl_amount = (current_price - entry_price) * abs(float(position_data.amount))
        else:
            # 空头持仓：盈亏金额 = (开仓价 - 现价) × 持仓数量
            pnl_amount = (entry_price - current_price) * abs(float(position_data.amount))
        
        # 计算盈亏百分比
        if position_data.margin and position_data.margin != 0:
            pnl_percent = float(pnl_amount / position_data.margin)
        else:
            # 如果没有保证金信息，使用价格变化百分比
            if position_data.direction == SignalDirection.LONG.value:
                pnl_percent = (current_price - entry_price) / entry_price
            else:
                pnl_percent = (entry_price - current_price) / entry_price
        
        return pnl_amount, pnl_percent
    
    def _calculate_indicators(self, market_data: MarketData) -> dict:
        """
        计算所有需要的技术指标
        
        Args:
            market_data: 市场数据
            
        Returns:
            dict: 包含所有指标值的字典
        """
        # 转换为numpy数组
        close_prices = np.array(market_data.close, dtype=float)
        high_prices = np.array(market_data.high, dtype=float)
        low_prices = np.array(market_data.low, dtype=float)
        
        indicators = {}
        
        # 计算EMA
        ema10 = talib.EMA(close_prices, timeperiod=self.ema_period_10)
        
        # 当前值和前值
        indicators['ema10_current'] = float(ema10[-1]) if len(ema10) > 0 and not np.isnan(ema10[-1]) else None
        indicators['ema10_prev'] = float(ema10[-2]) if len(ema10) > 1 and not np.isnan(ema10[-2]) else None
        
        # 计算MACD
        dif, dea, macd = talib.MACD(
            close_prices,
            fastperiod=self.macd_fast,
            slowperiod=self.macd_slow,
            signalperiod=self.macd_signal
        )
        
        # 当前值和前值
        indicators['dif_current'] = float(dif[-1]) if len(dif) > 0 and not np.isnan(dif[-1]) else None
        indicators['dif_prev'] = float(dif[-2]) if len(dif) > 1 and not np.isnan(dif[-2]) else None
        
        # 计算KDJ
        slowk, slowd = talib.STOCH(
            high_prices,
            low_prices,
            close_prices,
            fastk_period=self.kdj_period,
            slowk_period=self.kdj_k_period,
            slowk_matype=1,  # EMA平滑
            slowd_period=self.kdj_d_period,
            slowd_matype=1   # EMA平滑
        )
        
        # 当前值和前值
        indicators['k_current'] = float(slowk[-1]) if len(slowk) > 0 and not np.isnan(slowk[-1]) else None
        indicators['k_prev'] = float(slowk[-2]) if len(slowk) > 1 and not np.isnan(slowk[-2]) else None
        
        return indicators
    
    def _is_indicator_reversed(self, is_long: bool, curr: float, prev: float) -> bool:
        """
        检查单个指标是否反转
        
        Args:
            is_long: 是否为多头持仓
            curr: 当前指标值
            prev: 前一个指标值
            
        Returns:
            bool: 是否反转
        """
        # 多头：反转是当前值 < 前值（从上升转为下降）
        # 空头：反转是当前值 > 前值（从下降转为上升）
        return (curr < prev) if is_long else (curr > prev)
    
    def _check_indicator_reversal_status(
        self,
        position_data: Position,
        indicators: dict
    ) -> dict:
        """
        检查条件2的状态: EMA10、DIF值、K值三条参数都反转时自动平仓
        
        Args:
            position_data: 持仓数据
            indicators: 指标值字典
            
        Returns:
            dict: 包含反转状态信息的字典
                - reversal_count: 反转的指标数量
                - reversal_details: 反转的指标名称列表
        """
        # 检查数据有效性
        if not self._validate_indicators(indicators):
            return {'reversal_count': 0, 'reversal_details': []}
        
        is_long = position_data.direction == SignalDirection.LONG.value
        reversal_count = 0
        reversal_details = []
        
        # 定义要检查的指标列表
        indicator_checks = [
            ("EMA10", indicators['ema10_current'], indicators['ema10_prev']),
            ("DIF", indicators['dif_current'], indicators['dif_prev']),
            ("K值", indicators['k_current'], indicators['k_prev'])
        ]
        
        # 统一检查所有指标
        for name, curr, prev in indicator_checks:
            if self._is_indicator_reversed(is_long, curr, prev):
                reversal_count += 1
                reversal_details.append(name)
        
        return {
            'reversal_count': reversal_count,
            'reversal_details': reversal_details
        }
    
    def _check_indicator_reversal(
        self, 
        position_data: Position, 
        indicators: dict, 
        current_price: float
    ) -> Optional[StrategySignal]:
        """
        检查条件2: EMA10、DIF值、K值三条参数都反转时自动平仓
        
        Args:
            position_data: 持仓数据
            indicators: 指标值字典
            current_price: 当前价格
            
        Returns:
            Optional[StrategySignal]: 如果满足条件返回平仓信号，否则返回None
        """
        # 检查数据有效性
        if not self._validate_indicators(indicators):
            return None
        
        ema10_curr = indicators['ema10_current']
        ema10_prev = indicators['ema10_prev']
        dif_curr = indicators['dif_current']
        dif_prev = indicators['dif_prev']
        k_curr = indicators['k_current']
        k_prev = indicators['k_prev']
        
        # 判断反转
        # 反转定义：如果当前值相对于前值的变化方向与开仓时的趋势相反
        # 对于多头：开仓时是上升趋势（>前值），反转是下降趋势（<前值）
        # 对于空头：开仓时是下降趋势（<前值），反转是上升趋势（>前值）
        
        is_long = position_data.direction == SignalDirection.LONG.value
        reversal_count = 0
        reversal_details = []
        
        # 定义要检查的指标列表
        indicator_checks = [
            ("EMA10", ema10_curr, ema10_prev),
            ("DIF", dif_curr, dif_prev),
            ("K值", k_curr, k_prev)
        ]
        
        # 统一检查所有指标
        for name, curr, prev in indicator_checks:
            if self._is_indicator_reversed(is_long, curr, prev):
                reversal_count += 1
                reversal_details.append(name)
        
        # 如果三条都反转，则平仓
        if reversal_count == 3:
            # 构建条件详情，用于前端显示
            condition_passed = True  # 条件2已触发
            conditions_detail = []
            
            # 添加每个指标的反转状态
            all_indicators = [
                {"name": "EMA10", "current": ema10_curr, "prev": ema10_prev, "reversed": "EMA10" in reversal_details},
                {"name": "DIF", "current": dif_curr, "prev": dif_prev, "reversed": "DIF" in reversal_details},
                {"name": "K值", "current": k_curr, "prev": k_prev, "reversed": "K值" in reversal_details}
            ]
            
            for indicator in all_indicators:
                conditions_detail.append({
                    "name": f"{indicator['name']}反转",
                    "expression": f"{indicator['name']} 当前值 {indicator['current']:.4f} vs 前值 {indicator['prev']:.4f}",
                    "expression_raw": f"{indicator['name']}_reversal",
                    "passed": indicator['reversed'],
                    "rows": [
                        {
                            "label": f"{indicator['name']}当前值",
                            "value": f"{indicator['current']:.4f}",
                            "passed": indicator['reversed']
                        },
                        {
                            "label": f"{indicator['name']}前值",
                            "value": f"{indicator['prev']:.4f}",
                            "passed": indicator['reversed']
                        },
                        {
                            "label": "是否反转",
                            "value": "是" if indicator['reversed'] else "否",
                            "passed": indicator['reversed']
                        }
                    ]
                })
            
            timeframes_detail = [{
                "name": "15m",
                "conditions": conditions_detail,
                "connector": "and",  # 三条都反转
                "timeframe_passed": condition_passed
            }]
            
            return StrategySignal.create_exit_signal(
                direction=SignalDirection.LONG if is_long else SignalDirection.SHORT,
                signal_reason=SignalReason.EXIT,
                should_execute=True,
                price=current_price,
                reason=f"双叉平仓策略1.0-条件2: {len(reversal_details)}条指标反转 ({', '.join(reversal_details)})",
                metadata={
                    'strategy': 'double_cross_exit_v1',
                    'condition': '条件2',
                    'reversal_count': reversal_count,
                    'reversal_indicators': reversal_details,
                    'ema10_current': ema10_curr,
                    'ema10_prev': ema10_prev,
                    'dif_current': dif_curr,
                    'dif_prev': dif_prev,
                    'k_current': k_curr,
                    'k_prev': k_prev,
                    'timeframes': timeframes_detail,
                    'params_connector': 'or',
                    'overall_passed': True
                }
            )
        
        return None
    
    def _validate_indicators(self, indicators: dict) -> bool:
        """
        验证指标值的有效性
        
        Args:
            indicators: 指标值字典
            
        Returns:
            bool: 是否有效
        """
        required_keys = [
            'ema10_current', 'ema10_prev',
            'dif_current', 'dif_prev',
            'k_current', 'k_prev'
        ]
        
        for key in required_keys:
            if key not in indicators or indicators[key] is None:
                return False
        
        return True
    
    def get_required_timeframes(self) -> List[str]:
        """返回策略所需的时间框架"""
        return ["15m"]
