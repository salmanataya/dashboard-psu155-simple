import pandas as pd
import yfinance as yf
from sqlalchemy import create_engine, text
from datetime import datetime, timedelta
from dotenv import load_dotenv
import os

# ==========================================
# LOAD ENV
# ==========================================

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")

engine = create_engine(DATABASE_URL)

# ==========================================
# WEEKDAY CHECK
# ==========================================

today = datetime.today()

# 0=Monday, 4=Friday
if today.weekday() > 4:
    print("Weekend detected. Skip update.")
    exit()

print("Starting daily update...")

# ==========================================
# LOAD TICKER MASTER
# ==========================================

ticker_master = pd.read_sql(
    "SELECT * FROM ticker_master",
    engine
)

# ==========================================
# UPDATE STOCK PRICES
# ==========================================

for _, row in ticker_master.iterrows():

    ticker_id = row["ticker_id"]
    ticker = row["Ticker"]

    try:

        # ==================================
        # GET LATEST DATE
        # ==================================

        latest_query = text("""
            SELECT MAX(date) AS latest_date
            FROM stock_prices
            WHERE ticker_id = :ticker_id
        """)

        with engine.connect() as conn:
            latest_date = conn.execute(
                latest_query,
                {"ticker_id": int(ticker_id)}
            ).scalar()

        # ==================================
        # START DATE
        # ==================================

        if latest_date is None:
            start_date = "2000-01-01"

        else:
            start_date = (
                pd.to_datetime(latest_date)
                - timedelta(days=3)
            ).strftime("%Y-%m-%d")

        print(f"\n{ticker}")
        print(f"Download start date: {start_date}")

        # ==================================
        # DOWNLOAD
        # ==================================

        temp = yf.download(
            ticker,
            start=start_date,
            progress=False,
            auto_adjust=False
        )

        if temp.empty:
            print(f"No new data: {ticker}")
            continue

        # ==================================
        # FIX YFINANCE MULTIINDEX
        # ==================================

        if isinstance(temp.columns, pd.MultiIndex):
            temp.columns = temp.columns.get_level_values(0)

        temp = temp.reset_index()

        print("Columns:")
        print(temp.columns.tolist())

        # ==================================
        # DELETE EXISTING LAST 3 DAYS
        # ==================================

        delete_prices = text("""
            DELETE FROM stock_prices
            WHERE ticker_id = :ticker_id
            AND date >= :start_date
        """)

        delete_volume = text("""
            DELETE FROM stock_volume
            WHERE ticker_id = :ticker_id
            AND date >= :start_date
        """)

        with engine.begin() as conn:

            conn.execute(
                delete_prices,
                {
                    "ticker_id": int(ticker_id),
                    "start_date": start_date
                }
            )

            conn.execute(
                delete_volume,
                {
                    "ticker_id": int(ticker_id),
                    "start_date": start_date
                }
            )

        # ==================================
        # STOCK PRICES
        # ==================================

        prices = temp[["Date", "Close"]].copy()

        prices.columns = ["date", "close"]

        prices["ticker_id"] = ticker_id

        prices = prices[
            ["ticker_id", "date", "close"]
        ]

        prices["close"] = prices["close"].astype("float32")

        prices.to_sql(
            "stock_prices",
            engine,
            if_exists="append",
            index=False
        )

        # ==================================
        # STOCK VOLUME
        # ==================================

        volume = temp[["Date", "Volume"]].copy()

        volume.columns = ["date", "volume"]

        volume["ticker_id"] = ticker_id

        volume = volume[
            ["ticker_id", "date", "volume"]
        ]

        volume["volume"] = volume["volume"].astype("int64")

        volume.to_sql(
            "stock_volume",
            engine,
            if_exists="append",
            index=False
        )

        print(
            f"Updated {ticker}: "
            f"{len(prices)} price rows, "
            f"{len(volume)} volume rows"
        )

    except Exception as e:

        print(f"\nERROR {ticker}")
        print(type(e).__name__)
        print(e)

# ==========================================
# DELETE OLD VOLUME DATA (>30 DAYS)
# ==========================================

delete_query = text("""
    DELETE FROM stock_volume
    WHERE date < CURRENT_DATE - INTERVAL '30 days'
""")

with engine.begin() as conn:
    conn.execute(delete_query)

print("Old volume data deleted.")
print("Daily update completed.")
