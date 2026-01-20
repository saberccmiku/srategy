"""
动态止盈止损策略

根据持仓盈亏动态调整止盈止损点位，实现多级止盈止损逻辑
"""

from typing import Dict, List, Any, Optional, override
from app.engine.strategies.base.exit_strategy import ExitStrategy
from app.engine.strategies.model.market_data import MarketData
from app.engine.strategies.model.strategy_signal import StrategySignal, SignalDirection, SignalReason
from app.models.position import Position
from loguru import logger
# 移除循环导入 - 策略层不应该直接操作数据库


class DynamicProfitStopExitStrategy(ExitStrategy):
    def __init__(self,
                 stop_loss_percent: float = 0.03,  # 止损百分比 3% (P1)
                 position_update_callback=None,  # 持仓更新回调函数
                 **kwargs):
        params = {
            "stop_loss_percent": stop_loss_percent,
        }
        params.update(kwargs)
        super().__init__(**params)
        self.position_update_callback = position_update_callback
        
        # 定义多级止盈规则 - 按照新的需求定义
        # P1: <-5% (止损，在_should_impl中单独处理)
        # P2-P8: 固定规则，每个级别有范围
        self._profit_levels = [
            {"min_percent": 0.03, "max_percent": 0.06, "exit_percent": 0.01},   # P2: >3% 且 <=5%，回撤到<1%
            {"min_percent": 0.06, "max_percent": 0.10, "exit_percent": 0.03},   # P3: >6% 且 <=10%，回撤到<3%
            {"min_percent": 0.10, "max_percent": 0.16, "exit_percent": 0.06},   # P4: >10% 且 <=16%，回撤到<6%
            {"min_percent": 0.16, "max_percent": 0.25, "exit_percent": 0.12},  # P5: >16% 且 <=25%，回撤到<12%
            {"min_percent": 0.25, "max_percent": 0.36, "exit_percent": 0.20},  # P6: >25% 且 <=36%，回撤到<20%
            {"min_percent": 0.36, "max_percent": 0.50, "exit_percent": 0.30},  # P7: >36% 且 <=50%，回撤到<30%
            {"min_percent": 0.50, "max_percent": 0.60, "exit_percent": 0.42},  # P8: >50% 且 <=60%，回撤到<42%
        ]
        
        # P9: 10的整数倍数，回撤到整数的70%
        # 从60%开始: >60% 且 <=70%, >70% 且 <=80%, >80% 且 <=90%...
        self._ten_percent_multiples = []
        for multiple in range(6, 20):  # 从60%到190%
            min_percent = multiple * 0.1  # 0.6, 0.7, 0.8, 0.9, 1.0, 1.1, 1.2...
            max_percent = (multiple + 1) * 0.1  # 0.7, 0.8, 0.9, 1.0, 1.1, 1.2, 1.3...
            exit_percent = min_percent * 0.80  # 平仓线 = 级别 × 80%
            self._ten_percent_multiples.append({
                "min_percent": min_percent,
                "max_percent": max_percent,
                "exit_percent": exit_percent  # 60%→48%, 70%→56%, 80%→64%, 90%→72%...
            })

    @override
    def _should_impl(self, symbol: str = None, 
                    market_datas: List[MarketData] = None, position_data: Position = None) -> StrategySignal:
        """具体策略的平仓实现 - 多级止盈止损逻辑"""
        if not position_data or not market_datas:
            return StrategySignal.create_no_signal()
        
        # 获取当前价格（使用第一个时间框架的最新价格）
        current_price = market_datas[0].get_latest_price()
        # 获取最新时间戳
        current_timestamp = market_datas[0].get_latest_timestamp()
        
        # 使用Position对象的现有盈亏字段
        pnl_amount, pnl_percent = self._calculate_pnl(position_data, current_price)
        
        # 构建所有条件的详情（无论是否触发都需要）
        signal_reason = SignalReason.EXIT
        reason = "动态止盈止损策略: 条件未满足"

    
        # 构建metadata
        metadata = {
            'pnl_percent': pnl_percent,
            'pnl_amount': pnl_amount,
            'timeframes': [{
                "name": "15m",
                "conditions": [],
                "connector": "or",  # 任意条件满足即可
                "passed": False
            }],
            'params_connector': 'or',
            'overall_passed': False
        }

        
        # P1: 止损条件 - 亏损比例时自动平仓（可通过 stop_loss_percent 参数配置）
        p1_passed = pnl_percent <= -self.params['stop_loss_percent']
        metadata.timeframes.conditions.append({
            "name": "P1: 止损条件",
            "expression": f"盈亏百分比 {pnl_percent:.2%} <= 止损阈值 -{self.params['stop_loss_percent']:.2%}",
            "expression_raw": f"pnl_percent <= -{self.params['stop_loss_percent']}",
            "passed": p1_passed,
            "rows": [
                {
                    "leftObject": "当前盈亏百分比",
                    "leftValue": round(pnl_percent * 100, 2),
                    "operator": "<=",
                    "operatorDisplay": "小于等于",
                    "rightObject": f"止损阈值(-{self.params['stop_loss_percent'] * 100:.2f}%)",
                    "rightValue": round(-self.params['stop_loss_percent'] * 100, 2),
                    "rightType": "fixed",
                    "passed": p1_passed
                }
            ]
        })
        
        if p1_passed:
            metadata.timeframes.passed = True
            signal_reason = SignalReason.STOP_LOSS
            reason = f"止损触发(P1)，亏损{pnl_percent:.5%}"
        else:    
            # 检查多级止盈条件
            multi_level_result = self._check_multi_level_profit_exit(position_data, pnl_amount, pnl_percent, current_price, current_timestamp)

            if multi_level_result:

                metadata.timeframes.conditions.append(multi_level_result['condition_detail'])
                if multi_level_result['passed']:
                    metadata.timeframes.passed = True
                    signal_reason = SignalReason.TAKE_PROFIT
                    reason = multi_level_result['reason']
                    level = multi_level_result.get('level')

                metadata.update({
                    'peak_profit_amount': position_data.profit_peak_amount,
                    'peak_profit_percent': position_data.profit_peak_percentage,
                    'threshold_percent': position_data.profit_peak_threshold,
                    'drawdown_from_peak': multi_level_result.get('drawdown')
                })
        
        return StrategySignal.create_exit_signal(
            direction=SignalDirection.LONG if position_data.direction == SignalDirection.LONG.value else SignalDirection.SHORT,
            signal_reason=signal_reason,
            should_execute=metadata.timeframes.passed,
            price=current_price,
            reason=reason,
            metadata=metadata
        )
    
    
    def _check_multi_level_profit_exit(self, position_data: Position, pnl_amount: float, pnl_percent: float, current_timestamp: int) -> Optional[dict]:
        """检查多级止盈条件状态"""
        # 如果当前是盈利状态，更新盈利峰值记录
        if pnl_percent > 0:
            self._update_profit_peak(position_data, pnl_amount, pnl_percent, current_timestamp)
        
        # 检查是否触发止盈条件
        condition_passed = False
        drawdown = None


        if position_data.profit_peak_threshold is None:
            return None  # 如果没有设置阈值，不返回状态
        
        condition_passed = pnl_percent < position_data.profit_peak_threshold
        if position_data.profit_peak_percentage:
            drawdown = position_data.profit_peak_percentage - pnl_percent
        
        # 构建条件详情
        condition_detail = {
            "name": "多级止盈条件",
            "expression": f"当前盈利 {pnl_percent:.2%} < 回撤阈值 {position_data.profit_peak_threshold:.2%}" if position_data.profit_peak_threshold else "未设置回撤阈值",
            "expression_raw": f"pnl_percent < threshold",
            "passed": condition_passed,
            "rows": [
                {
                    "leftObject": "当前盈利百分比",
                    "leftValue": round(pnl_percent * 100, 2) if pnl_percent is not None else None,
                    "operator": "<",
                    "operatorDisplay": "小于",
                    "rightObject": f"回撤阈值({position_data.profit_peak_threshold * 100:.2f}%)" if position_data.profit_peak_threshold else "回撤阈值(N/A)",
                    "rightValue": round(position_data.profit_peak_threshold * 100, 2) if position_data.profit_peak_threshold else None,
                    "rightType": "fixed",
                    "passed": condition_passed
                }
            ]
        }
    
        
        return {
            'condition_detail': condition_detail,
            'passed': condition_passed,
            'reason': f"多级止盈触发，当前盈利{pnl_percent:.2%} < 回撤阈值{position_data.profit_peak_threshold:.2%}" if condition_passed else "多级止盈条件未满足",
            'drawdown': drawdown
        }
    
    def _update_profit_peak(self, position_data: Position, pnl_amount: float, pnl_percent: float, current_timestamp: int):
        """更新盈利峰值记录 - 按照8个组别的规则"""
        # 检查是否达到新的盈利级别
        threshold_percent = None
        
        # 合并所有盈利级别规则
        all_levels = self._profit_levels + self._ten_percent_multiples
        
        # 找到当前盈利百分比所在的级别范围
        for level in all_levels:
            min_percent = level["min_percent"]
            max_percent = level.get("max_percent", float('inf'))  # P9可能没有上限
            # 检查是否在当前级别的范围内：>min_percent 且 <=max_percent
            if pnl_percent > min_percent and pnl_percent <= max_percent:
                threshold_percent = level["exit_percent"]
                break  # 找到匹配的级别，退出循环
        
        # 如果达到盈利级别且当前盈利超过之前的峰值，则更新峰值记录
        if threshold_percent and (not position_data.profit_peak_amount or pnl_amount > position_data.profit_peak_amount):
            # 更新持仓对象的盈利峰值信息
            position_data.profit_peak_amount = pnl_amount
            position_data.profit_peak_percentage = pnl_percent
            position_data.profit_peak_threshold = threshold_percent
            position_data.profit_peak_time = current_timestamp
            
            # 确定是哪个组别
            # group_name = self._get_profit_group_name(pnl_percent)
            
            # logger.info(f"动态止盈止损策略 - 更新盈利峰值: {position_data.symbol} ({group_name}), "
            #     f"盈利{pnl_percent:.2%}({pnl_amount:.2f}USDT), "
            #     f"回撤阈值{threshold_percent:.1%}")
            
            # 通过回调函数更新数据库（如果提供了回调函数）
            if self.position_update_callback:
                try:
                    self.position_update_callback(position_data)
                except Exception as e:
                    logger.error(f"动态止盈止损策略 - 回调函数更新持仓数据失败: {e}")
            else:
                logger.warning("动态止盈止损策略 - 未提供持仓更新回调函数，数据仅更新在内存中")
    
    def _get_profit_group_name(self, pnl_percent: float) -> str:
        """获取盈利组别名称"""
        # 合并所有盈利级别规则
        all_levels = self._profit_levels + self._ten_percent_multiples
        
        # 找到当前盈利百分比所在的级别范围
        matched_level = None
        for level in all_levels:
            min_percent = level["min_percent"]
            max_percent = level.get("max_percent", float('inf'))
            if pnl_percent > min_percent and pnl_percent <= max_percent:
                matched_level = level
                break
        
        if matched_level:
            if matched_level in self._profit_levels:
                # P2-P8
                level_index = self._profit_levels.index(matched_level) + 2  # P2开始
                return f"P{level_index}(>{matched_level['min_percent']:.0%} 且 <={matched_level['max_percent']:.0%},回撤到<{matched_level['exit_percent']:.0%})"
            else:
                # P9: 10的整数倍数
                multiple = int(matched_level["min_percent"] * 10)
                return f"P9(>{matched_level['min_percent']:.0%} 且 <={matched_level['max_percent']:.0%},回撤到<{matched_level['exit_percent']:.0%})"
        else:
            return "未达到盈利组别"

    def get_required_timeframes(self) -> List[str]:
        """返回策略所需的时间框架"""
        # 此策略需要15m数据用于峰值回调检测
        return ["15m"]

    def _calculate_pnl(self, position_data: Position, current_price: float) -> tuple[float, float]:
        """计算盈亏金额和百分比"""
        entry_price = position_data.entry_price
        
        if position_data.direction == SignalDirection.LONG.value:
            # 多头持仓：盈亏金额 = (现价 - 开仓价) × 持仓数量
            pnl_amount = (current_price - entry_price) * abs(position_data.amount)
        else:
            # 空头持仓：盈亏金额 = (开仓价 - 现价) × 持仓数量
            pnl_amount = (entry_price - current_price) * abs(position_data.amount)
        
        # 计算盈亏百分比
        if position_data.margin and position_data.margin != 0:
            pnl_percent = pnl_amount / position_data.margin
        else:
            # 如果没有保证金信息，使用价格变化百分比
            pnl_percent = (current_price - entry_price) / entry_price if position_data.direction == SignalDirection.LONG.value else (entry_price - current_price) / entry_price
        
        return pnl_amount, pnl_percent
    
    
    def _get_profit_level_by_percent(self, profit_percent: float) -> Optional[Dict[str, Any]]:
        """根据盈利百分比获取对应的盈利级别"""
        # 合并所有盈利级别规则
        all_levels = self._profit_levels + self._ten_percent_multiples
        
        # 找到当前盈利百分比所在的级别范围
        for level in all_levels:
            min_percent = level["min_percent"]
            max_percent = level.get("max_percent", float('inf'))
            if profit_percent > min_percent and profit_percent <= max_percent:
                return level
        
        return None
    
    def _get_second_level_percent(self, current_peak_percent: float) -> Optional[float]:
        """
        获取前二级峰值的盈利比例（防瀑布行情）
        
        规则：
        - P2和P3因为没有前两级，不参与防瀑布行情，返回None
        - 其他级别返回前二级的最大盈利百分比
        例如：
        - P6(50%)的前二级是P4，返回P4的最大值16%
        - P5(25%)的前二级是P3，返回P3的最大值10%
        """
        # 合并所有盈利级别规则
        all_levels = self._profit_levels + self._ten_percent_multiples
        
        # 按最小盈利百分比排序
        sorted_levels = sorted(all_levels, key=lambda x: x["min_percent"])
        
        # 找到当前峰值对应的级别索引
        current_level_index = -1
        for i, level in enumerate(sorted_levels):
            min_percent = level["min_percent"]
            max_percent = level.get("max_percent", float('inf'))
            if current_peak_percent > min_percent and current_peak_percent <= max_percent:
                current_level_index = i
                break
        
        # P2和P3（索引0和1）因为没有前两级，不参与防瀑布行情
        if current_level_index < 2:
            return None
        
        # 返回前二级的最大盈利百分比（作为回撤目标）
        # 前二级 = 当前级别索引 - 2
        second_prev_level = sorted_levels[current_level_index - 2]
        return second_prev_level.get("max_percent", second_prev_level["min_percent"])    