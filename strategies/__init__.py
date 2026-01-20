# strategies __init__.py - 策略模块导入
"""
策略模块初始化文件

现在策略主要从数据库加载，此文件提供：
1. 向后兼容：支持从 impl 目录加载策略（mode=0）
2. 工具函数：从数据库获取策略信息
"""

from typing import Dict, Optional, List
import traceback
from loguru import logger
from app.db.session import SessionLocal
from app.models.strategy import Strategy as StrategyModel

# 通过 code 字段索引的缓存（用于 mode=0 的策略）
_impl_strategies_by_code: Dict[str, type] = {}

def _camel_to_snake(name: str) -> str:
    """
    将驼峰命名转换为蛇形命名
    例如: DynamicProfitStopExitStrategy -> dynamic_profit_stop_exit_strategy
    """
    import re
    # 在大写字母前插入下划线，然后转小写，移除开头的下划线
    s1 = re.sub('(.)([A-Z][a-z]+)', r'\1_\2', name)
    return re.sub('([a-z0-9])([A-Z])', r'\1_\2', s1).lower()

def _snake_to_camel(name: str) -> str:
    """
    将蛇形命名转换为驼峰命名
    例如: dynamic_profit_stop_exit_strategy -> DynamicProfitStopExitStrategy
    """
    components = name.split('_')
    return ''.join(word.capitalize() for word in components)

def _load_strategy_class_by_code(code: str) -> Optional[type]:
    """
    根据 code 字段从 impl 目录加载策略类
    
    Args:
        code: 策略代码（例如: "dynamic_profit_stop_exit_strategy"）
        
    Returns:
        策略类，如果加载失败则返回 None
    """
    # 检查缓存
    if code in _impl_strategies_by_code:
        return _impl_strategies_by_code[code]
    
    try:
        # 将 code 转换为类名
        class_name = _snake_to_camel(code)
        
        # 动态导入策略模块
        module_name = f"app.engine.strategies.impl.{code}"
        module = __import__(module_name, fromlist=[class_name])
        
        # 获取策略类
        if hasattr(module, class_name):
            strategy_class = getattr(module, class_name)
            # 缓存策略类
            _impl_strategies_by_code[code] = strategy_class
            return strategy_class
        else:
            logger.error(f"模块 {module_name} 中未找到类 {class_name}")
            return None
            
    except ImportError as e:
        logger.error(f"导入策略模块失败 (code={code}): {e}")
        return None
    except Exception as e:
        logger.error(f"加载策略类失败 (code={code}): {e}")
        logger.error(traceback.format_exc())
        return None

def get_strategy_by_id(strategy_id: int) -> Optional[StrategyModel]:
    """
    从数据库根据策略ID获取策略信息
    
    Args:
        strategy_id: 策略ID
        
    Returns:
        策略模型实例，如果不存在则返回 None
    """
    db = SessionLocal()
    try:
        strategy = db.query(StrategyModel).filter(StrategyModel.id == strategy_id).first()
        return strategy
    except Exception as e:
        logger.error(f"从数据库获取策略ID {strategy_id} 时出错: {e}")
        return None
    finally:
        db.close()


def get_strategies_from_db(
    strategy_type: Optional[str] = None,
    status: Optional[str] = None,
    owner_id: Optional[int] = None
) -> List[StrategyModel]:
    """
    从数据库获取策略列表
    
    Args:
        strategy_type: 策略类型（"entry" 或 "exit"），None 表示所有类型
        status: 策略状态（"active", "inactive", "paused", "error"），None 表示所有状态
        owner_id: 用户ID，None 表示所有用户
        
    Returns:
        策略列表
    """
    db = SessionLocal()
    try:
        query = db.query(StrategyModel)
        
        if strategy_type:
            query = query.filter(StrategyModel.type == strategy_type)
        
        if status:
            query = query.filter(StrategyModel.status == status)
        
        if owner_id:
            query = query.filter(StrategyModel.owner_id == owner_id)
        
        strategies = query.all()
        return strategies
    except Exception as e:
        logger.error(f"从数据库获取策略列表时出错: {e}")
        return []
    finally:
        db.close()


def get_entry_strategies_from_db(owner_id: Optional[int] = None) -> List[Dict]:
    """
    从数据库获取入场策略列表
    
    Args:
        owner_id: 用户ID，None 表示所有用户
        
    Returns:
        策略字典列表，每个字典包含 id, name, description, status 等字段
    """
    strategies = get_strategies_from_db(strategy_type="entry", owner_id=owner_id)
    return [
        {
            "id": s.id,
            "name": s.name,
            "description": s.description,
            "status": s.status,
            "code": s.params.get('code') if s.params and isinstance(s.params, dict) else None,
        }
        for s in strategies
    ]


def get_exit_strategies_from_db(owner_id: Optional[int] = None) -> List[Dict]:
    """
    从数据库获取出场策略列表
    
    Args:
        owner_id: 用户ID，None 表示所有用户
        
    Returns:
        策略字典列表，每个字典包含 id, name, description, status 等字段
    """
    strategies = get_strategies_from_db(strategy_type="exit", owner_id=owner_id)
    return [
        {
            "id": s.id,
            "name": s.name,
            "description": s.description,
            "status": s.status,
            "code": s.params.get('code') if s.params and isinstance(s.params, dict) else None,
        }
        for s in strategies
    ]

