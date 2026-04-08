import requests
from bs4 import BeautifulSoup
import psycopg2
from psycopg2 import OperationalError
from datetime import datetime
import time
from logging_config import setup_logging
from config import (
    RSS_URL, DB_CONFIG, TABLE_NAME,
    MAX_RETRIES, RETRY_DELAY_SEC
)

logger = setup_logging()

def create_table_if_not_exists(conn):
    """Создаёт таблицу, если её нет"""
    with conn.cursor() as cur:
        cur.execute(f"""
            CREATE TABLE IF NOT EXISTS {TABLE_NAME} (
                news_id SERIAL PRIMARY KEY,
                title TEXT,
                link TEXT UNIQUE,
                pub_date TIMESTAMP,
                description TEXT,
                category VARCHAR(100),
                author VARCHAR(200),
                full_text TEXT
            );
        """)
        conn.commit()
    logger.info(f"Таблица {TABLE_NAME} проверена/создана")

def get_existing_links(conn):
    """Возвращает множество уже загруженных ссылок"""
    with conn.cursor() as cur:
        cur.execute(f"SELECT link FROM {TABLE_NAME}")
        return {row[0] for row in cur.fetchall()}

def fetch_rss_with_retry():
    """Загружает RSS с повторами при ошибке"""
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            logger.info(f"Попытка {attempt} загрузить RSS: {RSS_URL}")
            response = requests.get(RSS_URL, timeout=30)
            response.raise_for_status()
            logger.info("RSS успешно загружен")
            return response.text
        except requests.RequestException as e:
            logger.error(f"Ошибка загрузки RSS (попытка {attempt}): {e}")
            if attempt < MAX_RETRIES:
                time.sleep(RETRY_DELAY_SEC)
            else:
                logger.critical("Не удалось загрузить RSS после всех попыток")
                raise
    return None

def parse_news_items(xml_content, existing_links):
    """Парсит XML и возвращает список новых новостей (не загруженных ранее)"""
    soup = BeautifulSoup(xml_content, "xml")
    items = soup.find_all('item')
    logger.info(f"Найдено всего новостей: {len(items)}")

    new_items = []
    skipped = 0

    for item in items:
        link = item.link.text if item.link else None
        if not link:
            continue

        if link in existing_links:
            skipped += 1
            continue

        news = {
            'title': item.title.text if item.title else None,
            'link': link,
            'pub_date': item.pubDate.text if item.pubDate else None,
            'description': item.description.text if item.description else None,
            'category': item.category.text if item.category else None,
            'author': item.author.text if item.author else None,
            'full_text': None
        }
        full_text_tag = item.find('rbc_news:full-text')
        if full_text_tag:
            news['full_text'] = full_text_tag.text

        new_items.append(news)

    logger.info(f"Новых новостей: {len(new_items)}, пропущено (уже есть): {skipped}")
    return new_items

def save_to_db(conn, news_list):
    """Сохраняет список новостей в БД"""
    insert_sql = f"""
        INSERT INTO {TABLE_NAME}
        (title, link, pub_date, description, category, author, full_text)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (link) DO NOTHING
    """
    inserted = 0
    with conn.cursor() as cur:
        for news in news_list:
            try:
                pub_date_parsed = None
                if news['pub_date']:
                    # парсим дату из формата "Sun, 02 Nov 2025 17:03:39 +0300"
                    pub_date_parsed = datetime.strptime(
                        news['pub_date'], '%a, %d %b %Y %H:%M:%S %z'
                    )
                cur.execute(insert_sql, (
                    news['title'],
                    news['link'],
                    pub_date_parsed,
                    news['description'],
                    news['category'],
                    news['author'],
                    news['full_text']
                ))
                if cur.rowcount > 0:
                    inserted += 1
            except Exception as e:
                logger.error(f"Ошибка вставки новости {news['link']}: {e}")
        conn.commit()
    logger.info(f"Вставлено новых записей: {inserted}")

def run_etl():
    """Основной ETL-процесс"""
    logger.info("=" * 50)
    logger.info("Запуск ETL для новостей RBC")
    start_time = time.time()

    # 1. Подключение к БД
    try:
        conn = psycopg2.connect(**DB_CONFIG)
        logger.info("Подключение к БД установлено")
    except OperationalError as e:
        logger.critical(f"Не удалось подключиться к БД: {e}")
        raise

    try:
        # 2. Создаём таблицу при необходимости
        create_table_if_not_exists(conn)

        # 3. Получаем уже загруженные ссылки
        existing_links = get_existing_links(conn)
        logger.info(f"Уже загружено новостей: {len(existing_links)}")

        # 4. Загружаем RSS с повторами
        rss_content = fetch_rss_with_retry()
        if not rss_content:
            return

        # 5. Парсим только новые новости
        new_news = parse_news_items(rss_content, existing_links)

        # 6. Сохраняем в БД
        if new_news:
            save_to_db(conn, new_news)
        else:
            logger.info("Нет новых новостей для загрузки")

        elapsed = time.time() - start_time
        logger.info(f"ETL завершён успешно за {elapsed:.2f} секунд")

    except Exception as e:
        logger.exception(f"Критическая ошибка в ETL: {e}")
        raise
    finally:
        conn.close()
        logger.info("Соединение с БД закрыто")

if __name__ == "__main__":
    run_etl()