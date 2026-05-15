import yfinance as yf
from datetime import datetime, time
import pandas as pd


def make_data_csv(ticker, stock_period):
  stock = yf.Ticker(ticker)

  if stock_period.lower() == 'ytd':
      start = datetime(datetime.now().year, 1, 1)
      data = stock.history(start=start, interval='1d')

  elif stock_period.lower() in ['max', 'all']:
      data = stock.history(period='max', interval='1d')

  else:
      interval_map = {
          '1d': '2m',
          '5d': '5m',
          '1mo': '30m',
          '3mo': '1h',
          '6mo': '1h',
          '1y': '1d',
          '2y': '1d',
          '5y': '1d'
      }

      interval = interval_map.get(stock_period, '1d')
      try:
          data = stock.history(period=stock_period, interval=interval)
      except Exception:
          data = stock.history(period=stock_period, interval='1d')


  # Filter out non-trading periods (weekends, holidays, after-hours) where
  # volume is 0 — these cause long connection lines across market closures
  if 'Volume' in data.columns:
      data = data[data['Volume'] > 0]


  # For intraday intervals, also filter to regular market hours only
  # (9:30 AM - 4:00 PM ET) to remove pre/after-market data that causes
  # long connecting lines between trading sessions
  intraday_intervals = {'2m', '5m', '15m', '30m', '1h'}
  if interval_map.get(stock_period, '1d') in intraday_intervals:
      data.index = pd.to_datetime(data.index)
      # Convert to Eastern Time if timezone-aware
      if data.index.tz is not None:
          data.index = data.index.tz_convert('America/New_York')
      market_open = time(9, 30)
      market_close = time(16, 0)
      data = data[
          (data.index.time >= market_open) &
          (data.index.time <= market_close)
      ]


  data.reset_index(inplace=True)  # move index into a column

  if 'Datetime' in data.columns:
      data.rename(columns={'Datetime': 'Date'}, inplace=True)
  elif 'Date' not in data.columns:
      # fallback: rename whatever the first column is
      data.rename(columns={data.columns[0]: 'Date'}, inplace=True)
  file_name = f"{ticker}_{stock_period}_graph_data.csv"
  data.to_csv(file_name, index=False)

if __name__ == '__main__':
  make_data_csv('BRK-B', '1d')