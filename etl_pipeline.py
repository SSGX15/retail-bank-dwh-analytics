import os
import random
from datetime import datetime, timedelta
import pandas as pd
import numpy as np
from faker import Faker
from sqlalchemy import create_engine
from dotenv import load_dotenv
load_dotenv()

# 1. НАСТРОЙКИ ПОДКЛЮЧЕНИЯ К БД
DB_USER = os.getenv('DB_USER', 'postgres')
DB_PASSWORD = os.getenv('DB_PASSWORD')
DB_HOST = os.getenv('DB_HOST', 'localhost')
DB_PORT = os.getenv('DB_PORT', '5432')
DB_NAME = os.getenv('DB_NAME', 'Bank_DWH')
if not DB_PASSWORD:
    raise ValueError("Не задан пароль DB_PASSWORD")
engine = create_engine(f'postgresql+psycopg2://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}')
fake = Faker('ru_RU')
np.random.seed(42)
random.seed(42)
print("Начинаем генерацию банковских данных...")

# 2. ГЕНЕРАЦИЯ ТАБЛИЦЫ КЛИЕНТОВ (dim_clients)
num_clients = 2000
regions = [
    'Минск', 'Минская обл.', 'Брестская обл.', 'Гродненская обл.',
    'Гомельская обл.', 'Витебская обл.', 'Могилевская обл.'
]
segments = ['Стандартный', 'Зарплатный', 'VIP']

clients_data = []
for i in range(1, num_clients + 1):
    clients_data.append({
        'client_id': i,
        'full_name': fake.name(),
        'region': np.random.choice(regions, p=[0.35, 0.15, 0.12, 0.10, 0.10, 0.09, 0.09]),
        'segment': np.random.choice(segments, p=[0.55, 0.35, 0.10]),
        'monthly_income': round(np.random.lognormal(mean=7.6, sigma=0.45), 2),  # Доход в BYN
        'registration_date': fake.date_between(start_date='-4y', end_date='-6m')
    })
df_clients = pd.DataFrame(clients_data)
# Имитация "грязных" данных: добавляем дубликаты и пропуски в доходах
df_clients = pd.concat([df_clients, df_clients.iloc[:15]], ignore_index=True)
df_clients.loc[np.random.choice(df_clients.index, 50), 'monthly_income'] = np.nan

# 3. ГЕНЕРАЦИЯ КРЕДИТОВ (fact_loans)
num_loans = 1500
products = ['Потребительский', 'Автокредит', 'Овердрафт', 'На жилье']
loans_data = []
for i in range(1, num_loans + 1):
    client_id = random.randint(1, num_clients)
    prod = np.random.choice(products, p=[0.50, 0.25, 0.15, 0.10])
    # Задаем реалистичные суммы (BYN), ставки и сроки под каждый продукт
    if prod == 'Потребительский':
        amount = round(random.uniform(1500, 25000), 2)
        rate = round(random.uniform(14.5, 17.5), 2)
        term = random.choice([12, 24, 36, 48])
    elif prod == 'Автокредит':
        amount = round(random.uniform(15000, 85000), 2)
        rate = round(random.uniform(13.5, 16.0), 2)
        term = random.choice([36, 48, 60, 84])
    elif prod == 'Овердрафт':
        amount = round(random.uniform(500, 5000), 2)
        rate = round(random.uniform(16.0, 18.0), 2)
        term = 12
    else:  # На жилье
        amount = round(random.uniform(40000, 180000), 2)
        rate = round(random.uniform(12.5, 14.5), 2)
        term = random.choice([120, 180, 240])
    issue_date = fake.date_between(start_date='-2y', end_date='-1m')
    loans_data.append({
        'loan_id': i,
        'client_id': client_id,
        'product_type': prod,
        'issue_date': issue_date,
        'loan_amount': amount,
        'interest_rate': rate,
        'term_months': term
    })
df_loans = pd.DataFrame(loans_data)

# 4. ГЕНЕРАЦИЯ ПЛАТЕЖЕЙ И ПРОСРОЧЕК (fact_payments)
payments_data = []
payment_id = 1
today = datetime(2026, 12, 25).date()
for _, loan in df_loans.iterrows():
    # Простой расчет ежемесячного платежа
    monthly_rate = (loan['interest_rate'] / 100) / 12
    plan_pmt = round(loan['loan_amount'] * (monthly_rate / (1 - (1 + monthly_rate) ** -loan['term_months'])), 2)
    # Имитируем риск дефолта для ~12% кредитов
    is_risky = random.random() < 0.12
    curr_date = loan['issue_date'] + timedelta(days=30)
    month_num = 1
    while curr_date <= today and month_num <= loan['term_months']:
        if is_risky and month_num > random.randint(2, 6):
            # Клиент вышел на просрочку
            fact_pmt = 0.0 if random.random() < 0.7 else round(plan_pmt * 0.5, 2)
            dpd = (today - curr_date).days
        else:
            fact_pmt = plan_pmt
            dpd = 0
        payments_data.append({
            'payment_id': payment_id,
            'loan_id': loan['loan_id'],
            'payment_date': curr_date,
            'plan_amount': plan_pmt,
            'fact_amount': fact_pmt,
            'days_past_due': max(0, dpd)
        })
        payment_id += 1
        month_num += 1
        curr_date += timedelta(days=30)
df_payments = pd.DataFrame(payments_data)

# 5. ГЕНЕРАЦИЯ ТРАНЗАКЦИЙ ПО КАРТАМ (fact_transactions)
tx_data = []
categories = ['Супермаркеты', 'АЗС', 'Кафе и рестораны', 'ЖКХ и связь', 'Одежда и обувь', 'Аптеки']
for i in range(1, 15001):
    client_id = random.randint(1, num_clients)
    # Имитация оттока: 20% клиентов перестали пользоваться картой более 3 месяцев назад
    if client_id % 5 == 0:
        tx_date = fake.date_between(start_date='-1y', end_date='-100d')
    else:
        tx_date = fake.date_between(start_date='-1y', end_date='today')
    tx_data.append({
        'tx_id': i,
        'client_id': client_id,
        'tx_date': tx_date,
        'amount': round(random.uniform(5.0, 450.0), 2),
        'category': np.random.choice(categories, p=[0.40, 0.15, 0.15, 0.15, 0.08, 0.07])
    })
df_transactions = pd.DataFrame(tx_data)

# 6. ETL-ОЧИСТКА ДАННЫХ (Data Cleaning)
print("Выполняем очистку данных...")
# Удаляем дубликаты клиентов
df_clients = df_clients.drop_duplicates(subset=['client_id'], keep='first')
# Заполняем пропуски в доходе медианным значением по сегменту клиента
df_clients['monthly_income'] = df_clients['monthly_income'].fillna(
    df_clients.groupby('segment')['monthly_income'].transform('median')
)
# Приводим даты к единому формату datetime
df_clients['registration_date'] = pd.to_datetime(df_clients['registration_date'])
df_loans['issue_date'] = pd.to_datetime(df_loans['issue_date'])
df_payments['payment_date'] = pd.to_datetime(df_payments['payment_date'])
df_transactions['tx_date'] = pd.to_datetime(df_transactions['tx_date'])

# 7. ЗАГРУЗКА В POSTGRESQL (DWH)
print(f"Загружаем таблицы в базу {DB_NAME}...")
df_clients.to_sql('dim_clients', engine, if_exists='replace', index=False)
df_loans.to_sql('fact_loans', engine, if_exists='replace', index=False)
df_payments.to_sql('fact_payments', engine, if_exists='replace', index=False)
df_transactions.to_sql('fact_transactions', engine, if_exists='replace', index=False)
print(f"Готово! Все 4 таблицы успешно загружены в {DB_NAME}.")
