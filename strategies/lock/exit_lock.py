"""
平仓锁定管理模块

用于管理机器人平仓后的锁定逻辑，防止在同一15分钟K线周期内重复开仓。
锁定是基于机器人（Robot）的，而不是交易对的。
"""

from typing import Optional
from datetime import datetime
from loguru import logger
from app.db.session import SessionLocal
from app.models.robot import Robot
from app.models.position import Position
from app.engine.strategies.model.market_data import MarketData
from app.crud import crud_robot


def get_15m_kline_timestamp(market_datas: list[MarketData], symbol: Optional[str] = None) -> Optional[int]:
    """
    获取当前15分钟K线的时间戳
    
    Args:
        market_datas: 市场数据列表
        symbol: 交易对符号（可选，如果market_datas中没有15分钟数据，会使用此参数主动获取）
        
    Returns:
        int: 15分钟K线的时间戳（毫秒），如果无法获取则返回None
    """
    try:
        # 查找15分钟数据
        market_data_15m = None
        for md in market_datas:
            if md and md.timeframe == "15m":
                market_data_15m = md
                break
        
        # 如果market_datas中没有15分钟数据，尝试主动获取
        if not market_data_15m and symbol:
            try:
                from app.tasks.kline_monitor import kline_monitor
                from app.engine.engine import TradingEngine
                
                # 获取15分钟K线数据
                tf_klines = kline_monitor.get_klines(symbol, "15m")
                if tf_klines:
                    # 创建TradingEngine实例来转换K线数据
                    trading_engine = TradingEngine()
                    market_data_15m = trading_engine.convert_kline_to_market_data(
                        tf_klines,
                        symbol=symbol,
                        timeframe="15m"
                    )
                    if market_data_15m:
                        logger.debug(f"主动获取15分钟K线数据成功: symbol={symbol}")
            except Exception as e:
                logger.warning(f"主动获取15分钟K线数据失败: symbol={symbol}, 错误={str(e)}")
        
        if not market_data_15m:
            logger.warning(f"无法找到15分钟K线数据: symbol={symbol}, market_datas_timeframes={[md.timeframe for md in market_datas if md]}")
            return None
        
        # 获取当前15分钟K线的时间戳（毫秒）
        timestamp = market_data_15m.get_latest_timestamp()
        return timestamp
    except Exception as e:
        logger.error(f"获取15分钟K线时间戳失败: {str(e)}")
        return None


def set_robot_exit_lock(robot_id: int, timestamp: int, reason: str = "P2触发") -> bool:
    """
    设置机器人平仓锁定（记录到Robot表的close_position_time字段）
    
    Args:
        robot_id: 机器人ID
        timestamp: 15分钟K线的时间戳（毫秒）
        reason: 锁定原因（用于日志）
        
    Returns:
        bool: 是否成功设置锁定
    """
    if not robot_id or not timestamp:
        return False
    
    db = None
    try:
        db = SessionLocal()
        robot = crud_robot.get_robot_cache_by_id(db, robot_id)
        if not robot:
            return False
        
        # 更新机器人的close_position_time字段
        robot.close_position_time = timestamp
        crud_robot.update(db, obj_in=robot)  # 使用 update 方法
        logger.info(f"🔒 [{reason}] 已锁定机器人 robot_id={robot_id}, 15m时间戳={timestamp}，当前K线内禁止开仓")
        return True
    except Exception as e:
        logger.error(f"设置机器人锁定失败: robot_id={robot_id}, 错误={str(e)}")
        if db:
            db.rollback()
        return False
    finally:
        if db:
            db.close()


def check_robot_exit_lock(robot_id: int, current_timestamp: int) -> bool:
    """
    检查机器人是否在同一15分钟K线内被锁定（不允许开仓）
    
    Args:
        robot_id: 机器人ID
        current_timestamp: 当前15分钟K线的时间戳（毫秒）
        
    Returns:
        bool: True表示在同一K线内被锁定（不允许开仓），False表示不在同一K线内（允许开仓）
    """
    if not robot_id or not current_timestamp:
        # 参数无效时允许开仓（避免因参数问题导致无法开仓）
        return False
    
    db = None
    try:
        robot = crud_robot.get_robot_cache_by_id(SessionLocal(), robot_id)
        if not robot:
            # 机器人不存在时允许开仓
            return False
        
        # 如果机器人没有锁定记录，允许开仓
        if not robot.close_position_time:
            return False
        
        locked_timestamp = robot.close_position_time
        
        # 如果当前时间戳与锁定的时间戳相同，说明在同一15分钟K线内
        if current_timestamp == locked_timestamp:
            return True
        
        # 不在同一K线内，允许开仓
        return False
    except Exception as e:
        logger.error(f"检查机器人锁定失败: robot_id={robot_id}, 错误={str(e)}")
        # 出错时允许开仓（避免因数据库问题导致无法开仓）
        return False
    finally:
        if db:
            db.close()


def get_current_15m_kline_timestamp() -> int:
    """
    获取当前时间所在的15分钟K线时间戳（毫秒）
    
    Returns:
        int: 15分钟K线的时间戳（毫秒）
    """
    now = datetime.now()
    # 计算当前时间所在的15分钟K线开始时间戳（毫秒）
    # 例如：14:37 -> 14:30:00的时间戳，14:23 -> 14:15:00的时间戳
    minute = now.minute
    minute_15m = (minute // 15) * 15  # 向下取整到15的倍数
    kline_start = now.replace(minute=minute_15m, second=0, microsecond=0)
    timestamp_ms = int(kline_start.timestamp() * 1000)
    return timestamp_ms


def set_robot_exit_lock_by_position(position: Position, market_datas: Optional[list[MarketData]] = None, reason: str = "手动平仓") -> bool:
    """
    通过持仓信息设置机器人平仓锁定
    
    Args:
        position: 持仓对象
        market_datas: 市场数据列表（可选，用于获取15分钟K线时间戳，如果未提供则使用当前时间计算）
        reason: 锁定原因（用于日志）
        
    Returns:
        bool: 是否成功设置锁定
    """
    if not position or not position.robot_id:
        return False
    
    # 优先使用market_datas获取15分钟K线时间戳，否则使用当前时间计算
    if market_datas:
        symbol = position.symbol
        if not symbol:
            return False
        timestamp = get_15m_kline_timestamp(market_datas, symbol=symbol)
    else:
        timestamp = get_current_15m_kline_timestamp()
    
    if not timestamp:
        return False
    
    return set_robot_exit_lock(position.robot_id, timestamp, reason)

