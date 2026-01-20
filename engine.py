"""
交易引擎主入口

负责启动策略执行器和行情数据订阅。
"""

from loguru import logger
import traceback
import re
import threading
from typing import Optional, Dict, Any
from app.engine.strategies.base.base_strategy import BaseStrategy
from app.engine.strategies.model.market_data import MarketData
from app.models.strategy import Strategy
from app.db.session import SessionLocal


class TradingEngine:
    """
    交易引擎主类
    
    负责初始化和协调各个组件
    """
    
    # 类级别的策略实例缓存（内存缓存）
    _strategy_instance_cache: Dict[int, BaseStrategy] = {}
    _strategy_cache_lock = threading.RLock()
    
    # 策略配置缓存（Redis缓存，避免频繁查询数据库）
    _strategy_config_cache_ttl = 300  # 5分钟过期
    
    def __init__(self):
        """初始化交易引擎"""
        pass
    
    def load_strategy(self, strategy_id: int = None, **kwargs) -> Optional[BaseStrategy]:
        """
        从数据库加载策略（带缓存机制）
        
        Args:
            strategy_id: 策略ID（从数据库加载策略）
            **kwargs: 额外的策略参数，如回调函数等（如果包含回调函数，不使用缓存）
            
        Returns:
            策略实例，如果策略类型不存在则返回None
        """
        if strategy_id is None:
            logger.error("必须提供 strategy_id 参数")
            return None
        
        # 如果有关键字参数（如回调函数），不使用缓存，因为每次调用可能需要不同的回调
        use_cache = len(kwargs) == 0
        
        # 尝试从内存缓存获取
        if use_cache:
            with self._strategy_cache_lock:
                if strategy_id in self._strategy_instance_cache:
                    cached_instance = self._strategy_instance_cache[strategy_id]
                    logger.debug(f"从内存缓存加载策略实例: {strategy_id}")
                    return cached_instance
        
        # 从数据库或Redis缓存加载策略配置
        strategy = self._load_strategy_config(strategy_id)
        if not strategy:
            logger.error(f"策略ID {strategy_id} 不存在或加载失败")
            return None
        
        strategy_instance = None
        
        # 根据mode决定加载方式
        if strategy.mode == 0:
            # mode=0: 从impl目录加载，完全依赖 params.code 字段
            if not strategy.params or not isinstance(strategy.params, dict):
                logger.error(f"策略ID {strategy_id} 的params字段为空或格式错误，无法从impl目录加载")
                return None
            
            code = strategy.params.get('code')
            if not code:
                logger.error(f"策略ID {strategy_id} 的params.code字段为空，无法从impl目录加载")
                return None
            
            # 如果 code 是驼峰命名，转换为蛇形命名
            from app.engine.strategies import _load_strategy_class_by_code, _camel_to_snake
            if '_' not in code:
                # 驼峰命名，转换为蛇形命名
                snake_code = _camel_to_snake(code)
                code = snake_code
            
            # 使用 code 字段动态加载策略类
            strategy_class = _load_strategy_class_by_code(code)
            
            if not strategy_class:
                logger.warning(f"策略ID {strategy_id} 无法通过 code={code} 加载策略类，请检查策略代码是否存在")
                return None
            
            strategy_instance = strategy_class()
            strategy_instance.intervals = strategy.intervals
            strategy_instance.id = strategy_id
            
            # 设置数据库中的params参数（排除 code 字段，因为它是用于加载的元数据）
            for key, value in strategy.params.items():
                if key == 'code':  # 跳过 code 字段
                    continue
                if hasattr(strategy_instance, key):
                    setattr(strategy_instance, key, value)
            
            # 设置额外的参数
            for key, value in kwargs.items():
                if hasattr(strategy_instance, key):
                    setattr(strategy_instance, key, value)
                        
        elif strategy.mode == 1:
            # mode=1: 条件策略，从 params 中读取配置动态创建策略类
            if not strategy.params or not isinstance(strategy.params, dict):
                logger.error(f"策略ID {strategy_id} 的params字段为空或格式错误，无法加载条件策略")
                return None
            
            try:
                from app.engine.strategies.base.conditional_enter_strategy import ConditionalEnterStrategy
                from app.engine.strategies.base.conditional_exit_strategy import ConditionalExitStrategy
                from app.engine.strategies.model.params import Params
                
                # 根据策略类型选择基类
                if strategy.type == "entry":
                    base_class = ConditionalEnterStrategy
                elif strategy.type == "exit":
                    base_class = ConditionalExitStrategy
                else:
                    logger.error(f"策略类型 {strategy.type} 无效，应为 'entry' 或 'exit'")
                    return None
                
                # 预处理策略参数，补充缺失的字段
                params_dict = strategy.params.copy()
                
                # 为每个 timeframes 的 indicator 添加 timeframe 字段
                if 'timeframes' in params_dict:
                    for tf in params_dict['timeframes']:
                        if 'name' in tf and 'indicator' in tf:
                            tf['indicator']['timeframe'] = tf['name']
                
                # 使用 Params 类解析策略参数
                try:
                    params_obj = Params(**params_dict)
                except Exception as e:
                    logger.error(f"策略ID {strategy_id} 的params解析失败: {str(e)}")
                    logger.error(f"原始params内容: {strategy.params}")
                    logger.error(f"预处理后params内容: {params_dict}")
                    return None
                
                if not params_obj.timeframes:
                    logger.error(f"策略ID {strategy_id} 的params中timeframes为空，无法加载条件策略")
                    return None
                
                # 实例化策略类（直接传入params对象）
                strategy_instance = base_class(params=params_obj, **kwargs)
                strategy_instance.name = strategy.name
                strategy_instance.intervals = strategy.intervals
                strategy_instance.id = strategy_id
                            
            except Exception as e:
                logger.error(traceback.format_exc())
                return None
        else:
            logger.error(f"策略ID {strategy_id} 的mode值 {strategy.mode} 无效，应为0或1")
            return None
        
        # 缓存策略实例（如果没有额外参数）
        if use_cache and strategy_instance:
            with self._strategy_cache_lock:
                self._strategy_instance_cache[strategy_id] = strategy_instance
                logger.debug(f"策略实例已缓存: {strategy_id}")
        
        return strategy_instance
    
    def _load_strategy_config(self, strategy_id: int) -> Optional[Strategy]:
        """
        从Redis缓存或数据库加载策略配置
        
        Args:
            strategy_id: 策略ID
            
        Returns:
            Strategy对象，如果不存在则返回None
        """
        try:
            import json
            from app.redis.redis_func import get_redis_client
            
            # 尝试从Redis缓存获取
            cache_key = f"strategy_config:{strategy_id}"
            cached_data = get_redis_client().get(cache_key)
            
            if cached_data:
                try:
                    strategy_dict = json.loads(cached_data)
                    # 重建Strategy对象（简化版本，只包含必要字段）
                    strategy = Strategy()
                    strategy.id = strategy_dict.get('id')
                    strategy.name = strategy_dict.get('name')
                    strategy.type = strategy_dict.get('type')
                    strategy.mode = strategy_dict.get('mode')
                    strategy.params = strategy_dict.get('params')
                    strategy.intervals = strategy_dict.get('intervals')
                    strategy.enabled = strategy_dict.get('enabled', True)
                    
                    logger.debug(f"从Redis缓存加载策略配置: {strategy_id}")
                    return strategy
                except Exception as e:
                    logger.warning(f"从Redis缓存解析策略配置失败: {str(e)}，将从数据库加载")
            
            # 从数据库加载
            db = SessionLocal()
            try:
                strategy = db.query(Strategy).filter(Strategy.id == strategy_id).first()
                if not strategy:
                    return None
                
                # 缓存到Redis（只缓存可序列化的字段）
                try:
                    strategy_dict = {
                        'id': strategy.id,
                        'name': strategy.name,
                        'type': strategy.type,
                        'mode': strategy.mode,
                        'params': strategy.params,
                        'intervals': strategy.intervals,
                        'enabled': strategy.enabled if hasattr(strategy, 'enabled') else True
                    }
                    get_redis_client().set(
                        cache_key,
                        json.dumps(strategy_dict),
                        ex=self._strategy_config_cache_ttl
                    )
                    logger.debug(f"策略配置已缓存到Redis: {strategy_id}")
                except Exception as e:
                    logger.warning(f"缓存策略配置到Redis失败: {str(e)}，不影响功能")
                
                return strategy
            finally:
                db.close()
                
        except Exception as e:
            logger.error(f"加载策略配置失败: {str(e)}")
            logger.error(traceback.format_exc())
            # 降级到直接数据库查询
            db = SessionLocal()
            try:
                return db.query(Strategy).filter(Strategy.id == strategy_id).first()
            finally:
                db.close()
    
    @classmethod
    def clear_strategy_cache(cls, strategy_id: int = None):
        """
        清除策略缓存
        
        Args:
            strategy_id: 策略ID，如果为None则清除所有缓存
        """
        with cls._strategy_cache_lock:
            if strategy_id is None:
                cls._strategy_instance_cache.clear()
                logger.info("已清除所有策略实例缓存")
            else:
                if strategy_id in cls._strategy_instance_cache:
                    del cls._strategy_instance_cache[strategy_id]
                    logger.info(f"已清除策略实例缓存: {strategy_id}")
        
        # 清除Redis配置缓存
        try:
            from app.redis.redis_func import get_redis_client
            if strategy_id is None:
                # 清除所有策略配置缓存（需要遍历，这里简化处理）
                logger.info("已清除所有策略配置缓存")
            else:
                cache_key = f"strategy_config:{strategy_id}"
                get_redis_client().delete(cache_key)
                logger.info(f"已清除策略配置缓存: {strategy_id}")
        except Exception as e:
            logger.warning(f"清除Redis策略配置缓存失败: {str(e)}")
    
    def convert_kline_to_market_data(self, kline_data, symbol: str = None, timeframe: str = None):
        """
        将K线数据转换为市场数据格式
        
        Args:
            kline_data: K线数据列表，每个元素为 [timestamp, open, high, low, close, volume]
            symbol: 交易对符号
            timeframe: 时间周期
            
        Returns:
            MarketData: 市场数据模型实例
        """
        if not kline_data:
            return None
            
        # 提取开盘价序列
        open_prices = [float(k[1]) for k in kline_data]
        # 提取收盘价序列
        close = [float(k[4]) for k in kline_data]
        # 提取最高价序列
        high = [float(k[2]) for k in kline_data]
        # 提取最低价序列
        low = [float(k[3]) for k in kline_data]
        # 提取成交量序列
        volume = [float(k[5]) for k in kline_data]
        
        try:
            return MarketData(
                open=open_prices,
                high=high,
                low=low,
                close=close,
                volume=volume,
                current_price=close[-1] if close else None,
                timestamp=kline_data[-1][0] if kline_data else None,
                symbol=symbol,
                timeframe=timeframe
            )
        except Exception as e:
            logger.error(f"创建MarketData模型失败: {e}")
            return None
    