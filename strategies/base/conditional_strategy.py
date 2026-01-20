"""
策略基类

所有交易策略必须继承此基类并实现相应方法。
"""

from .base_strategy import BaseStrategy
from typing import Dict, List, Any, Optional
from app.models.position import Position
from app.engine.strategies.model.strategy_signal import StrategySignal, SignalReason, SignalType, SignalDirection
from app.engine.strategies.model.market_data import MarketData
from app.engine.strategies.model.params import Indicator, Condition, Params
from app.engine.strategies.model.result import Result, BizResult
import numpy as np
import talib
import re
from loguru import logger


class ConditionalStrategy(BaseStrategy):
    """
    交易策略基类
    
    所有策略必须继承此类并实现相应方法

    策略里面指标值字段的命名规则：时间框架 + Indicator的字段名
    - 如果字段是集合（列表），用对应的数值，例如：1h_rsi_9, 1h_ema_9
    - 如果字段是对象，用对象名加对象里面的具体字段名，例如：1h_macd_dif, 1h_macd_macd, 1h_kdj_slowk, 1h_kdj_slowd
    - 命名方法统一使用 Indicator 类的静态方法：get_indicator_key
    """

    def calculate_indicator_results(self, market_datas: List[MarketData], params: Optional[Params] = None, 
                                   symbol: Optional[str] = None) -> BizResult:
        """
        根据Params对象和market_datas计算所有指标值
        返回 BizResult 对象，包含当前数据和上一数据
        
        指标命名规则：
        - 时间框架 + Indicator的字段名
        - 如果字段是集合（列表），用对应的数值，例如：1h_rsi_9, 1h_ema_9
        - 如果字段是对象，用对象名加对象里面的具体字段名，例如：1h_macd_dif, 1h_macd_macd, 1h_kdj_slowk, 1h_kdj_slowd
        - 命名方法统一使用 Indicator 类的静态方法：get_indicator_key
        
        Args:
            market_datas: 市场数据列表，包含多个时间框架的价格序列
            params: 策略参数对象（如果提供，将从中提取指标配置）
            symbol: 交易对符号（可选，用于日志记录）
        
        Returns:
            BizResult: BizResult 对象，包含当前数据和上一数据
        """
        if params is None:
            raise ValueError("必须提供params参数")
        
        current_results: List[Result] = []
        prev_results: List[Result] = []
        indicators_config = self.get_indicators_from_params(params)
        
        # 按时间框架组织市场数据
        market_data_by_timeframe = {}
        for data in market_datas:
            if data.timeframe:
                market_data_by_timeframe[data.timeframe] = data
        
        # 构建日志上下文信息
        strategy_info = f"策略={self.name}"
        symbol_info = f"交易对={symbol}" if symbol else ""
        context_info = ", ".join(filter(None, [strategy_info, symbol_info]))
        
        # 遍历每个时间框架的指标配置
        for indicator_config in indicators_config:
            tf = indicator_config.timeframe
            
            # 获取该时间框架的市场数据
            if tf not in market_data_by_timeframe:
                logger.warning(f"交易对={symbol} 缺少时间框架 {tf} 的市场数据" + (f" ({context_info})" if context_info else ""))
                continue
            
            market_data = market_data_by_timeframe[tf]
            
            # 检查数据有效性
            if not market_data.close or len(market_data.close) < 50:
                # logger.warning(f"交易对={symbol} 时间框架 {tf} 的数据不足，无法计算指标：收盘价数量={len(market_data.close)}，最小要求50")
                continue
            
            try:
                # 转换为 numpy 数组
                close_prices = np.array(market_data.close, dtype=float)
                high_prices = np.array(market_data.high, dtype=float) if market_data.high else close_prices
                low_prices = np.array(market_data.low, dtype=float) if market_data.low else close_prices
                
                # 检查数据有效性
                if np.any(np.isnan(close_prices)) or np.any(np.isinf(close_prices)) or np.any(close_prices <= 0):
                    logger.warning(f"交易对={symbol} 时间框架 {tf} 的数据包含无效值")
                    continue
                
                # 计算 RSI 指标
                if indicator_config.rsi:
                    for rsi_period in indicator_config.rsi:
                        if rsi_period is not None:
                            rsi_values = talib.RSI(close_prices, timeperiod=int(rsi_period))
                            key = Indicator.get_indicator_key(tf, "rsi", rsi_period)
                            # 当前值：使用最后一根K线（实时策略，可能未完成）
                            if len(rsi_values) > 0 and not np.isnan(rsi_values[-1]):
                                current_results.append(Result(
                                    key=key,
                                    value=float(rsi_values[-1])
                                ))
                            # 上一值：使用倒数第二根K线
                            if len(rsi_values) > 1 and not np.isnan(rsi_values[-2]):
                                prev_results.append(Result(
                                    key=key,
                                    value=float(rsi_values[-2])
                                ))
                
                # 计算 EMA 指标
                if indicator_config.ema:
                    for ema_period in indicator_config.ema:
                        if ema_period is not None:
                            ema_values = talib.EMA(close_prices, timeperiod=int(ema_period))
                            key = Indicator.get_indicator_key(tf, "ema", ema_period)
                            # 当前值：使用最后一根K线（实时策略，可能未完成）
                            if len(ema_values) > 0 and not np.isnan(ema_values[-1]):
                                current_results.append(Result(
                                    key=key,
                                    value=float(ema_values[-1])
                                ))
                            # 上一值：使用倒数第二根K线
                            if len(ema_values) > 1 and not np.isnan(ema_values[-2]):
                                prev_results.append(Result(
                                    key=key,
                                    value=float(ema_values[-2])
                                ))
                
                # 计算 MACD 指标
                if indicator_config.macd:
                    macd_config = indicator_config.macd
                    # 获取 MACD 参数
                    fastperiod = int(macd_config.dif) if macd_config.dif is not None else 12
                    slowperiod = int(macd_config.dea) if macd_config.dea is not None else 26
                    signalperiod = int(macd_config.macd) if macd_config.macd is not None else 9
                    
                    dif, dea, macd = talib.MACD(
                        close_prices,
                        fastperiod=fastperiod,
                        slowperiod=slowperiod,
                        signalperiod=signalperiod
                    )
                    
                    # DIF 值
                    dif_key = Indicator.get_indicator_key(tf, "macd", "dif")
                    # 当前值：使用最后一根K线（实时策略，可能未完成）
                    if len(dif) > 0 and not np.isnan(dif[-1]):
                        current_results.append(Result(
                            key=dif_key,
                            value=float(dif[-1])
                        ))
                    # 上一值：使用倒数第二根K线
                    if len(dif) > 1 and not np.isnan(dif[-2]):
                        prev_results.append(Result(
                            key=dif_key,
                            value=float(dif[-2])
                        ))
                    
                    # DEA 值
                    dea_key = Indicator.get_indicator_key(tf, "macd", "dea")
                    # 当前值：使用最后一根K线（实时策略，可能未完成）
                    if len(dea) > 0 and not np.isnan(dea[-1]):
                        current_results.append(Result(
                            key=dea_key,
                            value=float(dea[-1])
                        ))
                    # 上一值：使用倒数第二根K线
                    if len(dea) > 1 and not np.isnan(dea[-2]):
                        prev_results.append(Result(
                            key=dea_key,
                            value=float(dea[-2])
                        ))
                    
                    # MACD 值
                    macd_key = Indicator.get_indicator_key(tf, "macd", "macd")
                    # 当前值：使用最后一根K线（实时策略，可能未完成）
                    if len(macd) > 0 and not np.isnan(macd[-1]):
                        current_results.append(Result(
                            key=macd_key,
                            value=float(macd[-1])
                        ))
                    # 上一值：使用倒数第二根K线
                    if len(macd) > 1 and not np.isnan(macd[-2]):
                        prev_results.append(Result(
                            key=macd_key,
                            value=float(macd[-2])
                        ))
                
                # 计算 KDJ 指标
                if indicator_config.kdj:
                    kdj_config = indicator_config.kdj
                    # 获取 KDJ 参数（根据 KDJ 对象的字段：rsv, k, d）
                    rsv_period = int(kdj_config.rsv) if kdj_config.rsv is not None else 9
                    k_period = int(kdj_config.k) if kdj_config.k is not None else 3
                    d_period = int(kdj_config.d) if kdj_config.d is not None else 3
                    
                    # 计算 K 和 D 值（使用EMA平滑，matype=1表示EMA）
                    slowk, slowd = talib.STOCH(
                        high_prices,
                        low_prices,
                        close_prices,
                        fastk_period=rsv_period,
                        slowk_period=k_period,
                        slowk_matype=1,  # 使用EMA平滑（币安使用EMA）
                        slowd_period=d_period,
                        slowd_matype=1   # 使用EMA平滑（币安使用EMA）
                    )
                    
                    # 计算 J 值：J = 3*K - 2*D
                    slowj = 3 * slowk - 2 * slowd
                    
                    # K 值（使用字段名 k，生成键名 1h_kdj_k）
                    k_key = Indicator.get_indicator_key(tf, "kdj", "k")
                    # 当前值：使用最后一根K线（实时策略，可能未完成）
                    if len(slowk) > 0 and not np.isnan(slowk[-1]):
                        current_results.append(Result(
                            key=k_key,
                            value=float(slowk[-1])
                        ))
                    # 上一值：使用倒数第二根K线
                    if len(slowk) > 1 and not np.isnan(slowk[-2]):
                        prev_results.append(Result(
                            key=k_key,
                            value=float(slowk[-2])
                        ))
                    
                    # D 值（使用字段名 d，生成键名 1h_kdj_d）
                    d_key = Indicator.get_indicator_key(tf, "kdj", "d")
                    # 当前值：使用最后一根K线（实时策略，可能未完成）
                    if len(slowd) > 0 and not np.isnan(slowd[-1]):
                        current_results.append(Result(
                            key=d_key,
                            value=float(slowd[-1])
                        ))
                    # 上一值：使用倒数第二根K线
                    if len(slowd) > 1 and not np.isnan(slowd[-2]):
                        prev_results.append(Result(
                            key=d_key,
                            value=float(slowd[-2])
                        ))
                    
                    # J 值（使用字段名 j，生成键名 1h_kdj_j）
                    j_key = Indicator.get_indicator_key(tf, "kdj", "j")
                    # 当前值：使用最后一根K线（实时策略，可能未完成）
                    if len(slowj) > 0 and not np.isnan(slowj[-1]):
                        current_results.append(Result(
                            key=j_key,
                            value=float(slowj[-1])
                        ))
                    # 上一值：使用倒数第二根K线
                    if len(slowj) > 1 and not np.isnan(slowj[-2]):
                        prev_results.append(Result(
                            key=j_key,
                            value=float(slowj[-2])
                        ))
                
                # 计算 StochRSI 指标
                if indicator_config.stochrsi:
                    stochrsi_config = indicator_config.stochrsi
                    # 获取 StochRSI 参数
                    rsi_period = int(stochrsi_config.rsi) if stochrsi_config.rsi is not None else 14
                    stoch_period = int(stochrsi_config.stoch) if stochrsi_config.stoch is not None else 14
                    k_period = int(stochrsi_config.k) if stochrsi_config.k is not None else 3
                    d_period = int(stochrsi_config.d) if stochrsi_config.d is not None else 3
                    
                    # 使用 talib.STOCHRSI 计算 StochRSI（与币安一致）
                    # fastk: StochRSI的原始值
                    # fastd: 对fastk的第一次平滑（使用fastd_period和fastd_matype）
                    fastk, fastd = talib.STOCHRSI(
                        close_prices,
                        timeperiod=rsi_period,
                        fastk_period=stoch_period,
                        fastd_period=d_period,
                        fastd_matype=0  # 使用SMA平滑（币安使用SMA）
                    )
                    
                    # 对 fastk 进行 k_period 期 SMA 平滑，得到 StochRSI 值
                    stochrsi_k = talib.SMA(fastk, timeperiod=k_period)
                    
                    # 对 stochrsi_k 进行 d_period 期 SMA 平滑，得到 MAStochRSI 值
                    stochrsi_d = talib.SMA(stochrsi_k, timeperiod=d_period)
                    
                    # StochRSI 值（使用字段名 stochrsi，生成键名 1h_stochrsi_stochrsi）
                    stochrsi_key = Indicator.get_indicator_key(tf, "stochrsi", "stochrsi")
                    # 当前值：使用最后一根K线（实时策略，可能未完成）
                    if len(stochrsi_k) > 0 and not np.isnan(stochrsi_k[-1]):
                        current_results.append(Result(
                            key=stochrsi_key,
                            value=float(stochrsi_k[-1])
                        ))
                    # 上一值：使用倒数第二根K线
                    if len(stochrsi_k) > 1 and not np.isnan(stochrsi_k[-2]):
                        prev_results.append(Result(
                            key=stochrsi_key,
                            value=float(stochrsi_k[-2])
                        ))
                    
                    # MAStochRSI 值（使用字段名 ma，生成键名 1h_stochrsi_ma）
                    ma_stochrsi_key = Indicator.get_indicator_key(tf, "stochrsi", "ma")
                    # 当前值：使用最后一根K线（实时策略，可能未完成）
                    if len(stochrsi_d) > 0 and not np.isnan(stochrsi_d[-1]):
                        current_results.append(Result(
                            key=ma_stochrsi_key,
                            value=float(stochrsi_d[-1])
                        ))
                    # 上一值：使用倒数第二根K线
                    if len(stochrsi_d) > 1 and not np.isnan(stochrsi_d[-2]):
                        prev_results.append(Result(
                            key=ma_stochrsi_key,
                            value=float(stochrsi_d[-2])
                        ))
                
            except Exception as e:
                logger.error(f"计算时间框架 {tf} 的指标时出现异常: {e}")
                continue
        
        return BizResult(current=current_results, prev=prev_results)

    
    def evaluate_condition_expression(self, expression: str, biz_result: BizResult) -> bool:
        """
        评估条件表达式
        
        Args:
            expression: 条件表达式字符串
            biz_result: 指标计算结果（BizResult对象）
            
        Returns:
            bool: 表达式求值结果
        """
        import re
        
        # 构建指标值字典，方便查找
        current_dict = {r.key: r.value for r in biz_result.current}
        prev_dict = {r.key: r.value for r in biz_result.prev}
        
        # 清理表达式：移除注释和多余的空白
        # 1. 移除所有注释（# 及其后面的内容，直到行尾）
        expr = re.sub(r'#.*', '', expression)
        # 2. 移除多余的空白字符（包括换行、制表符等），但保留必要的空格
        expr = re.sub(r'\s+', ' ', expr)
        # 3. 去除首尾空白
        expr = expr.strip()
        
        # 替换 prev() 函数调用
        def replace_prev(match):
            key = match.group(1).strip()
            value = prev_dict.get(key, 0.0)
            if value is None:
                return "0.0"
            return str(float(value))
        
        # 替换 current() 函数调用
        def replace_current(match):
            key = match.group(1).strip()
            value = current_dict.get(key, 0.0)
            if value is None:
                return "0.0"
            return str(float(value))
        
        # 先替换 prev() 函数（避免替换 prev() 中的变量）
        prev_pattern = r'prev\s*\(\s*([^)]+)\s*\)'
        expr = re.sub(prev_pattern, replace_prev, expr)
        
        # 再替换 current() 函数
        current_pattern = r'current\s*\(\s*([^)]+)\s*\)'
        expr = re.sub(current_pattern, replace_current, expr)
        
        # 再次清理空白，确保表达式格式正确
        expr = re.sub(r'\s+', ' ', expr).strip()
        
        # 检查表达式是否为空
        if not expr:
            logger.warning(f"表达式为空: {expression}")
            return False
        
        try:
            # 安全地求值表达式（只允许基本的数学和逻辑运算）
            # 使用空的全局和局部命名空间，但允许基本的 Python 内置函数
            result = eval(expr, {"__builtins__": {}}, {})
            return bool(result)
        except Exception as e:
            logger.error(f"表达式求值失败: 原始表达式长度={len(expression)}, 转换后表达式长度={len(expr)}, 错误: {e}")
            logger.error(f"转换后表达式前500字符: {expr[:500]}")
            return False
    
    def get_indicators_from_params(self, params: Params) -> List[Indicator]:
        """
        从Params对象中提取所需的指标配置
        
        Args:
            params: 策略参数对象
            
        Returns:
            List[Indicator]: 指标配置列表
        """
        indicators = []
        for timeframe in params.timeframes:
            indicators.append(timeframe.indicator)
        return indicators
    
    def evaluate_timeframe_connector(self, params: Params, biz_result: BizResult, 
                                     direction: SignalDirection) -> Dict[str, bool]:
        """
        评估每个时间框架的条件连接符，返回每个时间框架的评估结果
        
        Args:
            params: 策略参数对象
            biz_result: 指标计算结果
            direction: 信号方向（LONG或SHORT）
            
        Returns:
            Dict[str, bool]: 时间框架名称到评估结果的映射
        """
        timeframe_results = {}
        
        for timeframe in params.timeframes:
            connector = timeframe.long if direction == SignalDirection.LONG else timeframe.short
            if not connector:
                timeframe_results[timeframe.name] = False
                continue
            
            # 评估该时间框架的连接符表达式
            result = self._evaluate_connector_expression(
                connector.connector,
                connector.conditions,
                biz_result
            )
            timeframe_results[timeframe.name] = result
        
        return timeframe_results
    
    def _evaluate_connector_expression(self, connector_expr: str, conditions: List[Condition], 
                                       biz_result: BizResult) -> bool:
        """
        评估连接符表达式（例如："条件1 or 条件2"）
        
        Args:
            connector_expr: 连接符表达式字符串
            conditions: 条件列表
            biz_result: 指标计算结果
            
        Returns:
            bool: 表达式求值结果
        """
        if not connector_expr or not conditions:
            return False
        
        # 构建条件名称到评估结果的映射
        condition_results = {}
        for condition in conditions:
            condition_results[condition.name] = self.evaluate_condition_expression(
                condition.expression,
                biz_result
            )
        
        # 替换表达式中的条件名称为对应的布尔值
        expr = connector_expr.strip()
        
        # 替换条件名称（例如："条件1" -> "True" 或 "False"）
        for condition_name, result in condition_results.items():
            # 使用单词边界匹配，避免部分匹配
            pattern = r'\b' + re.escape(condition_name) + r'\b'
            # 将布尔值转换为字符串，但保持Python可评估的格式
            bool_str = "True" if result else "False"
            expr = re.sub(pattern, bool_str, expr)
        
        # 清理空白
        expr = re.sub(r'\s+', ' ', expr).strip()
        
        if not expr:
            return False
        
        try:
            # 安全地求值表达式，提供True和False作为内置值
            result = eval(expr, {"__builtins__": {}, "True": True, "False": False}, {})
            return bool(result)
        except Exception as e:
            logger.error(f"连接符表达式求值失败: {connector_expr}, 转换后表达式: {expr}, 错误: {e}")
            return False
    
    def evaluate_params_connector(self, params: Params, timeframe_results: Dict[str, bool]) -> bool:
        """
        评估时间框架之间的连接符表达式（例如："60m and 30m and 15m"）
        
        Args:
            params: 策略参数对象
            timeframe_results: 每个时间框架的评估结果
            
        Returns:
            bool: 整体表达式求值结果
        """
        if not params.connector:
            return False
        
        expr = params.connector.strip()
        
        # 替换时间框架名称为对应的布尔值
        for timeframe_name, result in timeframe_results.items():
            # 使用单词边界匹配，避免部分匹配
            pattern = r'\b' + re.escape(timeframe_name) + r'\b'
            # 将布尔值转换为字符串，但保持Python可评估的格式
            bool_str = "True" if result else "False"
            expr = re.sub(pattern, bool_str, expr)
        
        # 清理空白
        expr = re.sub(r'\s+', ' ', expr).strip()
        
        if not expr:
            return False
        
        try:
            # 安全地求值表达式，提供True和False作为内置值
            result = eval(expr, {"__builtins__": {}, "True": True, "False": False}, {})
            return bool(result)
        except Exception as e:
            logger.error(f"时间框架连接符表达式求值失败: {params.connector}, 转换后表达式: {expr}, 错误: {e}")
            return False
    
    def _collect_condition_details_with_table_rows(self, params: Params, biz_result: BizResult, 
                                                   direction: SignalDirection) -> Dict[str, Any]:
        """
        收集条件检查的详细信息（包含表格行数据，用于前端显示）
        
        Args:
            params: 策略参数对象
            biz_result: 指标计算结果
            direction: 信号方向
            
        Returns:
            Dict: 包含时间框架、条件详情和表格行数据的字典
        """
        # 构建指标值字典
        current_dict = {r.key: r.value for r in biz_result.current}
        prev_dict = {r.key: r.value for r in biz_result.prev}
        
        # 收集所有指标值（用于兼容）
        indicators = {}
        for key, value in current_dict.items():
            indicators[key] = {
                "current": value,
                "prev": prev_dict.get(key),
                "passed": None
            }
        
        # 评估每个时间框架的条件连接符
        timeframe_results = self.evaluate_timeframe_connector(params, biz_result, direction)
        
        # 评估时间框架之间的连接符
        overall_passed = self.evaluate_params_connector(params, timeframe_results)
        
        # 构建详细的条件信息
        timeframes_detail = []
        
        for timeframe_config in params.timeframes:
            tf_name = timeframe_config.name
            connector_config = timeframe_config.long if direction == SignalDirection.LONG else timeframe_config.short
            
            if not connector_config:
                continue
            
            # 评估该时间框架的连接符
            timeframe_passed = self._evaluate_connector_expression(
                connector_config.connector,
                connector_config.conditions,
                biz_result
            )
            
            # 解析每个条件的详细信息（包含表格行数据）
            conditions_detail = []
            for condition in connector_config.conditions:
                # 评估条件是否满足
                condition_passed = self.evaluate_condition_expression(condition.expression, biz_result)
                
                # 解析条件表达式为表格行数据
                condition_rows = self._parse_condition_to_table_rows(
                    condition.expression, current_dict, prev_dict
                )
                
                # 生成友好的表达式显示
                expression_display = self._format_condition_expression(
                    condition.expression, []
                )
                
                conditions_detail.append({
                    "name": condition.name,
                    "expression": expression_display,
                    "expression_raw": condition.expression,
                    "passed": condition_passed,
                    "rows": condition_rows  # 表格行数据
                })
            
            timeframes_detail.append({
                "name": tf_name,
                "conditions": conditions_detail,
                "connector": connector_config.connector,
                "timeframe_passed": timeframe_passed
            })
        
        return {
            "timeframes": timeframes_detail,
            "params_connector": params.connector or "",
            "overall_passed": overall_passed,
            "direction": direction.value,
            "indicators": indicators  # 保留用于兼容
        }
    
    def _parse_condition_expression(self, expression: str, biz_result: BizResult) -> List[Dict]:
        """
        解析条件表达式，返回每个子条件的详细信息
        
        Args:
            expression: 条件表达式
            biz_result: 指标计算结果
            
        Returns:
            List[Dict]: 子条件列表，每个包含左值、右值、运算符和是否满足
        """
        import re
        
        current_dict = {r.key: r.value for r in biz_result.current}
        prev_dict = {r.key: r.value for r in biz_result.prev}
        
        sub_conditions = []
        
        # 移除外层括号并按 and 分割
        expr = expression.strip()
        if expr.startswith('(') and expr.endswith(')'):
            expr = expr[1:-1]
        
        parts = re.split(r'\s+and\s+', expr, flags=re.IGNORECASE)
        
        for part in parts:
            part = part.strip()
            if not part:
                continue
            
            # 匹配比较表达式
            match = re.match(
                r'(current|prev)\(([^)]+)\)\s*(>=|<=|==|!=|>|<)\s*(?:(current|prev)\(([^)]+)\)|(\d+\.?\d*))',
                part
            )
            
            if match:
                left_type, left_key, operator, right_type, right_key, right_num = match.groups()
                
                # 获取左值
                left_value = current_dict.get(left_key) if left_type == 'current' else prev_dict.get(left_key)
                
                # 获取右值
                if right_num is not None:
                    right_value = float(right_num)
                    right_key_display = right_num
                else:
                    right_value = current_dict.get(right_key) if right_type == 'current' else prev_dict.get(right_key)
                    right_key_display = right_key
                
                # 计算是否满足
                passed = False
                if left_value is not None and right_value is not None:
                    if operator == '>':
                        passed = left_value > right_value
                    elif operator == '<':
                        passed = left_value < right_value
                    elif operator == '>=':
                        passed = left_value >= right_value
                    elif operator == '<=':
                        passed = left_value <= right_value
                    elif operator == '==':
                        passed = left_value == right_value
                    elif operator == '!=':
                        passed = left_value != right_value
                
                sub_conditions.append({
                    "left_key": left_key,
                    "left_value": left_value,
                    "left_type": left_type,
                    "operator": operator,
                    "right_key": right_key_display,
                    "right_value": right_value,
                    "right_type": right_type or "number",
                    "passed": passed
                })
        
        return sub_conditions

    def check_conditions_from_params(self, market_datas: List[MarketData], params: Params,
                                     signal_type: SignalType, direction: SignalDirection,
                                     position_data: Position = None, symbol: Optional[str] = None) -> StrategySignal:
        """
        根据Params对象检查条件（支持多时间框架和连接符）
        
        Args:
            market_datas: 市场数据列表
            params: 策略参数对象
            signal_type: 信号类型（ENTER 或 EXIT）
            direction: 信号方向（LONG 或 SHORT）
            position_data: 持仓信息（平仓时需要，用于匹配持仓方向）
            symbol: 交易对符号（可选，用于日志记录）
            
        Returns:
            StrategySignal: 信号对象
        """
        # 如果是平仓，需要检查条件方向是否与持仓方向匹配
        if signal_type == SignalType.EXIT and position_data:
            position_direction = position_data.direction if hasattr(position_data, 'direction') else None
            if position_direction and direction.value != position_direction:
                return StrategySignal.create_no_signal()
            # 如果没有提供symbol，从position_data中获取
            if not symbol and hasattr(position_data, 'symbol'):
                symbol = position_data.symbol
        
        # 计算指标结果
        biz_result = self.calculate_indicator_results(market_datas, params, symbol=symbol)
        
        # 评估每个时间框架的条件连接符
        timeframe_results = self.evaluate_timeframe_connector(params, biz_result, direction)
        
        # 评估时间框架之间的连接符
        overall_passed = self.evaluate_params_connector(params, timeframe_results)
        
        # ✅ 无论条件是否满足，都收集条件详情（用于前端显示）
        condition_details = self._collect_condition_details_with_table_rows(params, biz_result, direction)
        
        # 获取当前价格
        current_price = market_datas[0].get_latest_price() if market_datas else 0.0
        
        if overall_passed:
            # 条件满足，返回执行信号
            if signal_type == SignalType.ENTER:
                return StrategySignal.create_enter_signal(
                    direction=direction,
                    signal_reason=SignalReason.ENTER,
                    should_execute=True,
                    price=current_price,
                    reason=f"{self.name} - {direction.value}开仓信号",
                    indicators=condition_details.get("indicators", {}),
                    metadata=condition_details  # 包含完整的条件详情和表格行数据
                )
            else:  # EXIT
                return StrategySignal.create_exit_signal(
                    direction=direction,
                    signal_reason=SignalReason.EXIT,
                    should_execute=True,
                    price=current_price,
                    reason=f"{self.name} - {direction.value}平仓信号",
                    indicators=condition_details.get("indicators", {}),
                    metadata=condition_details  # 包含完整的条件详情和表格行数据
                )
        else:
            # 条件不满足，但仍返回信号（包含条件详情，用于前端显示）
            if signal_type == SignalType.ENTER:
                return StrategySignal.create_enter_signal(
                    direction=direction,
                    signal_reason=SignalReason.ENTER,
                    should_execute=False,
                    price=current_price,
                    reason=f"{self.name} - {direction.value}条件未满足",
                    indicators=condition_details.get("indicators", {}),
                    metadata=condition_details  # 包含完整的条件详情和表格行数据
                )
            else:  # EXIT
                return StrategySignal.create_exit_signal(
                    direction=direction,
                    signal_reason=SignalReason.EXIT,
                    should_execute=False,
                    price=current_price,
                    reason=f"{self.name} - {direction.value}条件未满足",
                    indicators=condition_details.get("indicators", {}),
                    metadata=condition_details  # 包含完整的条件详情和表格行数据
                )
    
    def get_indicator_match_status(self, market_datas: List[MarketData], params: Params, 
                                   direction: SignalDirection, symbol: Optional[str] = None) -> List[Dict[str, Any]]:
        """
        获取策略指标的满足条件状态，方便前端显示
        
        例如：空单需求前RSI > 现RSI，目前符合就是true
        
        Args:
            market_datas: 市场数据列表
            params: 策略参数对象
            direction: 信号方向（LONG 或 SHORT）
            symbol: 交易对符号（可选，用于日志记录）
            
        Returns:
            List[Dict]: 指标状态列表，每个包含：
                - indicator: 指标名称（例如：MACD DIF, KDJ K, RSI等）
                - timeframe: 时间框架（例如：15m, 1h）
                - prevValue: 前一个值
                - currentValue: 当前值
                - maMatch: 是否满足均线策略条件（基于条件表达式判断）
                - longMatch: 是否满足长线策略条件（基于条件表达式判断）
        """
        if params is None:
            return []
        
        # 计算指标结果
        biz_result = self.calculate_indicator_results(market_datas, params, symbol=symbol)
        
        # 构建指标值字典
        current_dict = {r.key: r.value for r in biz_result.current}
        prev_dict = {r.key: r.value for r in biz_result.prev}
        
        # 收集所有指标及其状态
        indicator_status_list = []
        
        # 遍历每个时间框架
        for timeframe_config in params.timeframes:
            tf_name = timeframe_config.name
            indicator_config = timeframe_config.indicator
            
            # 获取该方向的条件配置
            connector_config = timeframe_config.long if direction == SignalDirection.LONG else timeframe_config.short
            if not connector_config or not connector_config.conditions:
                continue
            
            # 收集该时间框架的所有条件中涉及的指标
            involved_indicators = set()
            for condition in connector_config.conditions:
                # 解析条件表达式，提取涉及的指标
                indicators_in_condition = self._extract_indicators_from_expression(condition.expression)
                involved_indicators.update(indicators_in_condition)
            
            # 为每个涉及的指标创建状态记录
            for indicator_key in involved_indicators:
                # 解析指标键名，获取指标类型和名称
                indicator_info = self._parse_indicator_key(indicator_key)
                if not indicator_info:
                    continue
                
                indicator_type = indicator_info['type']
                field_or_period = indicator_info['field_or_period']
                
                # 生成友好的指标名称
                indicator_name = self._get_indicator_display_name(indicator_type, field_or_period)
                
                # 获取当前值和前值
                current_value = current_dict.get(indicator_key)
                prev_value = prev_dict.get(indicator_key)
                
                # 判断是否满足条件（遍历所有条件，检查该指标是否满足）
                ma_match = None
                long_match = None
                
                # 检查每个条件
                for condition in connector_config.conditions:
                    # 检查该指标是否在该条件中
                    if indicator_key in self._extract_indicators_from_expression(condition.expression):
                        # 评估该条件是否满足
                        condition_passed = self.evaluate_condition_expression(condition.expression, biz_result)
                        
                        # 判断该指标在该条件中的角色
                        indicator_role = self._get_indicator_role_in_condition(
                            condition.expression, indicator_key, current_value, prev_value
                        )
                        
                        if indicator_role:
                            # 如果指标在条件中，判断该指标是否满足条件
                            indicator_satisfied = self._check_indicator_satisfies_condition(
                                condition.expression, indicator_key, current_value, prev_value
                            )
                            
                            # 如果条件整体满足，且指标也满足，则标记为true
                            if condition_passed and indicator_satisfied:
                                if ma_match is None:
                                    ma_match = True
                                if long_match is None:
                                    long_match = True
                            elif not condition_passed:
                                # 条件不满足，但指标可能满足（用于显示）
                                if ma_match is None:
                                    ma_match = False
                                if long_match is None:
                                    long_match = False
                
                # 如果ma_match和long_match都是None，尝试简单的趋势判断
                if ma_match is None and current_value is not None and prev_value is not None:
                    # 对于空单：前值 > 当前值 为满足
                    # 对于多单：前值 < 当前值 为满足
                    if direction == SignalDirection.SHORT:
                        ma_match = prev_value > current_value
                        long_match = prev_value > current_value
                    else:
                        ma_match = prev_value < current_value
                        long_match = prev_value < current_value
                
                indicator_status_list.append({
                    "indicator": indicator_name,
                    "timeframe": tf_name,
                    "prevValue": round(prev_value, 2) if prev_value is not None else None,
                    "currentValue": round(current_value, 2) if current_value is not None else None,
                    "maMatch": ma_match,
                    "longMatch": long_match,
                    "key": indicator_key  # 保留原始键名，便于调试
                })
        
        return indicator_status_list
    
    def _parse_condition_to_table_rows(self, expression: str, current_dict: Dict[str, float], 
                                       prev_dict: Dict[str, float]) -> List[Dict[str, Any]]:
        """
        解析条件表达式为表格行数据
        
        例如：prev(15m_rsi_16) > current(15m_rsi_16) 
        返回：
        [{
            "leftObject": "前RSI(15m_16)",
            "leftValue": 5.5,
            "operator": ">",
            "rightObject": "现RSI(15m_16)",
            "rightValue": 4.3,
            "rightType": "indicator",  # "indicator" 或 "fixed"
            "passed": True
        }]
        
        Args:
            expression: 条件表达式
            current_dict: 当前指标值字典
            prev_dict: 前一个指标值字典
            
        Returns:
            List[Dict]: 表格行数据列表
        """
        import re
        
        rows = []
        
        # 清理表达式：移除注释和多余的空白
        expr = re.sub(r'#.*', '', expression)
        expr = re.sub(r'\s+', ' ', expr).strip()
        
        # 移除外层括号
        if expr.startswith('(') and expr.endswith(')'):
            expr = expr[1:-1]
        
        # 按 and 分割多个子条件
        parts = re.split(r'\s+and\s+', expr, flags=re.IGNORECASE)
        
        for part in parts:
            part = part.strip()
            if not part:
                continue
            
            # 匹配比较表达式：current/prev(key) operator (current/prev(key) | number)
            match = re.match(
                r'(current|prev)\s*\(\s*([^)]+)\s*\)\s*(>=|<=|==|!=|>|<)\s*(?:(current|prev)\s*\(\s*([^)]+)\s*\)|(\d+\.?\d*))',
                part
            )
            
            if not match:
                continue
            
            left_type, left_key, operator, right_type, right_key, right_num = match.groups()
            
            # 解析左值
            left_indicator_info = self._parse_indicator_key(left_key)
            if not left_indicator_info:
                continue
            
            left_indicator_name = self._get_indicator_display_name(
                left_indicator_info['type'], 
                left_indicator_info['field_or_period']
            )
            left_value = current_dict.get(left_key) if left_type == 'current' else prev_dict.get(left_key)
            left_object = f"{'现' if left_type == 'current' else '前'}{left_indicator_name}({left_key})"
            
            # 解析右值
            if right_num is not None:
                # 固定值
                right_value = float(right_num)
                right_object = str(right_num)
                right_type_str = "fixed"
            else:
                # 指标值
                right_indicator_info = self._parse_indicator_key(right_key)
                if not right_indicator_info:
                    continue
                
                right_indicator_name = self._get_indicator_display_name(
                    right_indicator_info['type'],
                    right_indicator_info['field_or_period']
                )
                right_value = current_dict.get(right_key) if right_type == 'current' else prev_dict.get(right_key)
                right_object = f"{'现' if right_type == 'current' else '前'}{right_indicator_name}({right_key})"
                right_type_str = "indicator"
            
            # 计算是否满足
            passed = False
            if left_value is not None and right_value is not None:
                if operator == '>':
                    passed = left_value > right_value
                elif operator == '<':
                    passed = left_value < right_value
                elif operator == '>=':
                    passed = left_value >= right_value
                elif operator == '<=':
                    passed = left_value <= right_value
                elif operator == '==':
                    passed = left_value == right_value
                elif operator == '!=':
                    passed = left_value != right_value
            
            # 运算符显示名称
            operator_map = {
                '>': '大于',
                '<': '小于',
                '>=': '大于等于',
                '<=': '小于等于',
                '==': '等于',
                '!=': '不等于'
            }
            operator_display = operator_map.get(operator, operator)
            
            rows.append({
                "leftObject": left_object,
                "leftValue": round(left_value, 2) if left_value is not None else None,
                "operator": operator,
                "operatorDisplay": operator_display,
                "rightObject": right_object,
                "rightValue": round(right_value, 2) if right_value is not None else None,
                "rightType": right_type_str,
                "passed": passed
            })
        
        return rows
    
    def _parse_condition_to_display(self, expression: str, current_dict: Dict[str, float], 
                                    prev_dict: Dict[str, float]) -> List[Dict[str, Any]]:
        """
        解析条件表达式，提取指标信息用于显示（保留用于兼容）
        
        Args:
            expression: 条件表达式
            current_dict: 当前指标值字典
            prev_dict: 前一个指标值字典
            
        Returns:
            List[Dict]: 指标详情列表
        """
        import re
        from app.engine.strategies.model.params import Indicator
        
        indicators_detail = []
        
        # 匹配 current(key) 或 prev(key)
        pattern = r'(current|prev)\s*\(\s*([^)]+)\s*\)'
        matches = re.findall(pattern, expression)
        
        for match_type, key in matches:
            if key not in current_dict and key not in prev_dict:
                continue
            
            # 解析指标键名
            indicator_info = self._parse_indicator_key(key)
            if not indicator_info:
                continue
            
            indicator_type = indicator_info['type']
            field_or_period = indicator_info['field_or_period']
            
            # 生成友好的指标名称
            indicator_name = self._get_indicator_display_name(indicator_type, field_or_period)
            
            # 获取值
            if match_type == 'current':
                value = current_dict.get(key)
                value_type = 'current'
            else:
                value = prev_dict.get(key)
                value_type = 'prev'
            
            indicators_detail.append({
                "key": key,
                "name": indicator_name,
                "prevValue": round(prev_dict.get(key), 2) if prev_dict.get(key) is not None else None,
                "currentValue": round(current_dict.get(key), 2) if current_dict.get(key) is not None else None,
                "value": round(value, 2) if value is not None else None,
                "valueType": value_type
            })
        
        return indicators_detail
    
    def _format_condition_expression(self, expression: str, indicators_detail: List[Dict[str, Any]]) -> str:
        """
        格式化条件表达式为友好的显示格式
        
        例如：prev(15m_rsi_16) > current(15m_rsi_16) -> 前RSI(5.5) > 当RSI(4.3)
        
        Args:
            expression: 原始条件表达式
            indicators_detail: 指标详情列表
            
        Returns:
            str: 格式化后的表达式
        """
        import re
        
        # 创建指标键名到显示信息的映射
        indicator_map = {}
        for ind in indicators_detail:
            indicator_map[ind['key']] = ind
        
        # 替换 prev(key) 为 前指标名(值)
        def replace_prev(match):
            key = match.group(1).strip()
            if key in indicator_map:
                ind = indicator_map[key]
                value = ind.get('prevValue', '?')
                name = ind.get('name', key)
                return f"前{name}({value})"
            return match.group(0)
        
        # 替换 current(key) 为 当指标名(值)
        def replace_current(match):
            key = match.group(1).strip()
            if key in indicator_map:
                ind = indicator_map[key]
                value = ind.get('currentValue', '?')
                name = ind.get('name', key)
                return f"当{name}({value})"
            return match.group(0)
        
        # 先替换 prev，再替换 current
        expr = expression
        expr = re.sub(r'prev\s*\(\s*([^)]+)\s*\)', replace_prev, expr)
        expr = re.sub(r'current\s*\(\s*([^)]+)\s*\)', replace_current, expr)
        
        # 替换运算符为中文（可选）
        expr = expr.replace('>=', '≥').replace('<=', '≤').replace('==', '=').replace('!=', '≠')
        
        return expr
    
    def _extract_indicators_from_expression(self, expression: str) -> List[str]:
        """
        从条件表达式中提取所有涉及的指标键名
        
        Args:
            expression: 条件表达式
            
        Returns:
            List[str]: 指标键名列表
        """
        indicators = []
        # 匹配 current(key) 或 prev(key) 中的 key
        pattern = r'(?:current|prev)\s*\(\s*([^)]+)\s*\)'
        matches = re.findall(pattern, expression)
        for match in matches:
            key = match.strip()
            if key and key not in indicators:
                indicators.append(key)
        return indicators
    
    def _parse_indicator_key(self, key: str) -> Optional[Dict[str, Any]]:
        """
        解析指标键名，提取时间框架、指标类型和字段/周期
        
        Args:
            key: 指标键名，例如 "15m_rsi_16", "15m_macd_dif"
            
        Returns:
            Dict: 包含 timeframe, type, field_or_period 的字典，如果解析失败返回None
        """
        # 格式：{timeframe}_{type}_{field_or_period}
        parts = key.split('_', 2)
        if len(parts) < 3:
            return None
        
        timeframe = parts[0]
        indicator_type = parts[1]
        field_or_period = parts[2]
        
        # 尝试将 field_or_period 转换为数字（如果是周期）
        try:
            field_or_period = float(field_or_period)
        except ValueError:
            pass  # 保持为字符串（字段名）
        
        return {
            "timeframe": timeframe,
            "type": indicator_type,
            "field_or_period": field_or_period
        }
    
    def _get_indicator_display_name(self, indicator_type: str, field_or_period: Any) -> str:
        """
        获取指标的友好显示名称
        
        Args:
            indicator_type: 指标类型
            field_or_period: 字段名或周期值
            
        Returns:
            str: 友好显示名称
        """
        type_map = {
            "macd": "MACD",
            "kdj": "KDJ",
            "rsi": "RSI",
            "stochrsi": "StochRSI",
            "ema": "EMA"
        }
        
        type_name = type_map.get(indicator_type, indicator_type.upper())
        
        if isinstance(field_or_period, (int, float)):
            return f"{type_name}({int(field_or_period)})"
        else:
            field_map = {
                "dif": "DIF",
                "dea": "DEA",
                "macd": "MACD",
                "k": "K",
                "d": "D",
                "j": "J",
                "stochrsi": "StochRSI",
                "ma": "MA"
            }
            field_name = field_map.get(str(field_or_period), str(field_or_period).upper())
            return f"{type_name} {field_name}"
    
    def _get_indicator_role_in_condition(self, expression: str, indicator_key: str, 
                                        current_value: Optional[float], prev_value: Optional[float]) -> Optional[Dict[str, Any]]:
        """
        获取指标在条件中的角色（左值还是右值，运算符等）
        
        Args:
            expression: 条件表达式
            indicator_key: 指标键名
            current_value: 当前值
            prev_value: 前值
            
        Returns:
            Dict: 包含 role, operator 等信息，如果指标不在条件中返回None
        """
        # 简化实现：检查指标是否在表达式中
        if indicator_key not in expression:
            return None
        
        return {"in_expression": True}
    
    def _check_indicator_satisfies_condition(self, expression: str, indicator_key: str,
                                           current_value: Optional[float], prev_value: Optional[float]) -> bool:
        """
        检查指标是否满足条件
        
        Args:
            expression: 条件表达式
            indicator_key: 指标键名
            current_value: 当前值
            prev_value: 前值
            
        Returns:
            bool: 是否满足条件
        """
        if current_value is None or prev_value is None:
            return False
        
        # 查找包含该指标的比较表达式
        # 例如：prev(15m_rsi_16) > current(15m_rsi_16)
        pattern = rf'(?:prev|current)\s*\(\s*{re.escape(indicator_key)}\s*\)\s*(>=|<=|==|!=|>|<)\s*(?:prev|current)\s*\(\s*{re.escape(indicator_key)}\s*\)'
        match = re.search(pattern, expression)
        
        if match:
            operator = match.group(1)
            # 检查表达式是 prev > current 还是 current > prev
            if f'prev({indicator_key})' in expression[:match.start()]:
                # prev > current 的情况
                if operator == '>':
                    return prev_value > current_value
                elif operator == '>=':
                    return prev_value >= current_value
                elif operator == '<':
                    return prev_value < current_value
                elif operator == '<=':
                    return prev_value <= current_value
            else:
                # current > prev 的情况
                if operator == '>':
                    return current_value > prev_value
                elif operator == '>=':
                    return current_value >= prev_value
                elif operator == '<':
                    return current_value < prev_value
                elif operator == '<=':
                    return current_value <= prev_value
        
        # 如果没有找到明确的比较，返回False
        return False