"""
数据库模块 - 负责数据库初始化和连接管理
"""
import sqlite3
from pathlib import Path
from typing import Optional
import logging

# 配置日志
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class Database:
    """数据库管理类"""
    
    def __init__(self, db_path: Optional[str] = None):
        """
        初始化数据库连接
        
        Args:
            db_path: 数据库文件路径，如果为None则使用默认路径
        """
        # 使用配置文件或环境变量来获取路径，避免硬编码
        if db_path is None:
            # 获取项目根目录
            project_root = Path(__file__).resolve().parent.parent
            db_path = str(project_root / "data" / "trading.db")
            
        self.db_path = db_path
        self.conn: Optional[sqlite3.Connection] = None
        self._connect()
        self._init_tables()
    
    def _connect(self) -> None:
        """建立数据库连接"""
        try:
            # 确保数据库目录存在
            db_dir = Path(self.db_path).parent
            db_dir.mkdir(parents=True, exist_ok=True)
            
            self.conn = sqlite3.connect(self.db_path)
            self.conn.row_factory = sqlite3.Row
            logger.info(f"数据库连接成功: {self.db_path}")
        except sqlite3.Error as e:
            logger.error(f"数据库连接失败: {e}")
            raise
    
    def _init_tables(self) -> None:
        """初始化数据库表"""
        if not self.conn:
            logger.error("数据库未连接，无法初始化表")
            return
            
        try:
            cursor = self.conn.cursor()
            
            # 创建trade_signals表
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS trade_signals (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    symbol TEXT NOT NULL,
                    signal_type TEXT NOT NULL,
                    price REAL,
                    volume INTEGER,
                    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
                )
            """)
            
            # 创建kline_data表
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS kline_data (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    symbol TEXT NOT NULL,
                    open_time DATETIME NOT NULL,
                    open_price REAL,
                    high_price REAL,
                    low_price REAL,
                    close_price REAL,
                    volume REAL,
                    quote_volume REAL,
                    UNIQUE(symbol, open_time)
                )
            """)
            
            self.conn.commit()
            logger.info("数据库表初始化完成")
        except sqlite3.Error as e:
            logger.error(f"初始化数据库表失败: {e}")
            self.conn.rollback()
            raise
    
    def close(self) -> None:
        """关闭数据库连接"""
        if self.conn:
            try:
                self.conn.close()
                logger.info("数据库连接已关闭")
            except sqlite3.Error as e:
                logger.error(f"关闭数据库连接失败: {e}")
            finally:
                self.conn = None
    
    def __enter__(self):
        """上下文管理器入口"""
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        """上下文管理器退出"""
        self.close()