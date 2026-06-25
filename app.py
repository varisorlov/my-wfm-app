import streamlit as st
import pandas as pd
import sqlite3
import math

# Настройка страницы
st.set_page_config(page_title="WFM Система 1 Линии", layout="wide")
st.title("📊 Моя WFM-Система: Прогноз на 3-4 Квартал")

# ПОДГОТОВКА ДАННЫХ СО СКРИНШОТА
# Месяц -> [План заказов, Прогноз чатов в день, Норма часов, Абсентеизм]
screenshot_data = {
    "Июль": [4301556, 2706, 184, 0.12],
    "Август": [4829862, 3038, 160, 0.12],
    "Сентябрь": [4796798, 3118, 176, 0.10],
    "Октябрь": [4997155, 3143, 176, 0.12],
    "Ноябрь": [5464100, 3552, 168, 0.12],
    "Декабрь": [6446969, 4055, 176, 0.12]
}

# 1. ПОДКЛЮЧЕНИЕ К БАЗЕ SQLite
conn = sqlite3.connect("wfm_database_v2.db")
cursor = conn.cursor()

# Создаем таблицу под расширенные метрики
cursor.execute("""
CREATE TABLE IF NOT EXISTS quarterly_wfm (
    month TEXT PRIMARY KEY,
    orders INT,
    chats_per_day INT,
    norm_hours INT,
    absenteeism REAL,
    aht INT DEFAULT 200,
    occ REAL DEFAULT 0.85
)
""")
conn.commit()

# Заполняем базу реальными данными со скрина, если она чистая
cursor.execute("SELECT COUNT(*) FROM quarterly_wfm")
if cursor.fetchone()[0] == 0:
    for m_name, values in screenshot_data.items():
        cursor.execute(
            "INSERT INTO quarterly_wfm VALUES (?, ?, ?, ?, ?, 200, 0.85)",
            (m_name, values[0], values[1], values[2], values[3])
        )
    conn.commit()

# --- БЛОК 1: ВЫБОР МЕСЯЦА И ВЫВОД Operational МЕТРИК ---
st.header("⚙️ Выбор периода и метрики КЦ")

# Выпадающий список месяцев точно как в таблице
selected_month = st.selectbox("Выбери месяц для планирования:", list(screenshot_data.keys()))

# Загружаем данные по выбранному месяцу из базы
df_current = pd.read_sql_query(f"SELECT * FROM quarterly_wfm WHERE month = '{selected_month}'", conn)
row = df_current.iloc[0]

# Поля ввода, заполненные твоими реальными данными
col1, col2, col3, col4 = st.columns(4)
with col1:
    orders = st.number_input("План заказов бизнеса", value=int(row['orders']), step=1000)
with col2:
    chats_per_day = st.number_input("Средний прогноз чатов в день", value=int(row['chats_per_day']), step=50)
with col3:
    norm_hours = st.number_input("Норма часов", value=int(row['norm_hours']))
with col4:
    abs_val = st.number_input("Целевой Абсентеизм (дробью)", value=float(row['absenteeism']), step=0.01, format="%.2f")

col_aht, col_occ = st.columns(2)
with col_aht:
    aht = st.number_input("Целевой AHT (сек)", value=int(row['aht']))
with col_occ:
    occ = st.number_input("Занятость операторов (OCC/Utz)", value=float(row['occ']), step=0.05)

# Расчет общего Contact Rate за месяц на основе дневного прогноза, масштабированного на 30 дней для примерного понимания
estimated_monthly_chats = chats_per_day * 30
cr_calc = (estimated_monthly_chats / orders) * 100

# Вывод ключевых показателей на экран
st.markdown("### 📊 Рассчитанные коэффициенты:")
c_metric1, c_metric2 = st.columns(2)
with c_metric1:
    st.metric(label="Примерный Contact Rate (CR)", value=f"{cr_calc:.3f}%")
with c_metric2:
    st.metric(label="Целевой Абсентеизм (%)", value=f"{abs_val * 100:.0f}%")

if st.button("💾 Сохранить изменения для месяца: " + selected_month):
    cursor.execute("""
        UPDATE quarterly_wfm 
        SET orders=?, chats_per_day=?, norm_hours=?, absenteeism=?, aht=?, occ=? 
        WHERE month=?
    """, (orders, chats_per_day, norm_hours, abs_val, aht, occ, selected_month))
    conn.commit()
    st.success(f"Данные за {selected_month} успешно сохранены!")

st.markdown("---")

# --- БЛОК 2: ПОЧАСОВОЙ ПРОФИЛЬ И РАСЧЕТ ОПЕРАТИВНОГО ШТАТА ---
st.header(f"📈 Интрадей-планирование и вывод линии ({selected_month})")

# Базовый профиль распределения дневного трафика по часам (в % от дневного объема)
# Сумма коэффициентов = 1.0. Пик приходится на дневное и вечернее время.
hourly_distribution = [
    0.02, 0.01, 0.005, 0.005, 0.01, 0.02, 0.03, 0.04, 0.06, 0.07, 0.075, 0.075, 
    0.07, 0.065, 0.06, 0.06, 0.065, 0.06, 0.055, 0.045, 0.04, 0.035, 0.025, 0.015
]

# Считаем чаты на каждый час на основе выбранного дневного прогноза чатов
calculated_hours_chats = [round(chats_per_day * pct) for pct in hourly_distribution]

hours_list = list(range(24))
df_hours = pd.DataFrame([calculated_hours_chats], columns=hours_list, index=["Прогноз чатов в этот час"])

st.subheader("Почасовой прогноз входящих чатов (можно редактировать прямо в таблице):")
edited_df = st.data_editor(df_hours)

final_chats = edited_df.iloc[0].tolist()

# Расчет необходимого штата на каждый час по полной формуле WFM
required_staff = []
for c_hour in final_chats:
    # Чистый FTE на линии в этот час
    fte_on_line = (c_hour * aht / 3600 / occ)
    # Пересчет в итоговые головы сотрудников с учетом абсентеизма и производственного календаря
    staff_needed = (fte_on_line / (1 - abs_val)) * (165 / norm_hours)
    required_staff.append(math.ceil(staff_needed))

# Собираем финальный датафрейм
df_result = pd.DataFrame({
    "Час суток": hours_list,
    "Прогноз чатов (шт)": final_chats,
    "Требуемый штат в час (чел)": required_staff
}).set_index("Час суток")

# График
st.subheader("📊 График потребности вывода людей на линию по часам")
st.bar_chart(df_result["Требуемый штат в час (чел)"])

# Итоговая таблица
st.subheader("📋 Сводная почасовая таблица")
st.dataframe(df_result.T)

conn.close()