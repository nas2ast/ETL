# Конфигурация ETL для загрузки новостей RBC

# Настройки RSS
RSS_URL = 'https://rssexport.rbc.ru/rbcnews/news/30/full.rss'

# Настройки базы данных
DB_CONFIG = {
    'host': 'localhost',
    'database': 'etl',
    'user': 'postgres',
    'password': '290204',
    'port': '5432'
}

# Настройки логирования
LOG_FILE = 'etl.log'
LOG_LEVEL = 'INFO'  # DEBUG, INFO, WARNING, ERROR

# Настройки повторных попыток
MAX_RETRIES = 3
RETRY_DELAY_SEC = 5  # секунд между попытками

# Таблица в БД
TABLE_NAME = 'rbc_news'