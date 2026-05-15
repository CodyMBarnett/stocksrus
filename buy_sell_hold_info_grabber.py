import logging
import math
import os
import time
from datetime import datetime, timedelta
from pathlib import Path


import pandas as pd
import pandas_market_calendars as mcal
import requests
import yfinance as yf
from dotenv import load_dotenv


logging.getLogger("yfinance").setLevel(logging.CRITICAL)


load_dotenv()


FINNHUB_API_KEY = os.getenv("FINNHUB_API_KEY")
BASE_DIR = Path(__file__).resolve().parent
TICKER_FILE = BASE_DIR / "stan_tickers.txt"
OUTPUT_PREFIX = "stock_analysis_"
OUTPUT_SUFFIX = ".csv"


KNOWN_INVERSE_OR_LEVERAGED = {
   "SQQQ", "TQQQ", "SOXS", "SOXL", "SPXS", "SPXL", "UVXY", "SVXY"
}


ETF_LIKE = {
   "SPY", "QQQ", "IWM", "DIA", "VOO", "ARKK", "BITO", "HYG", "XLF", "XLE", "GLD", "SLV",
   *KNOWN_INVERSE_OR_LEVERAGED,
}




# ----------------------------------------
# Small helpers
# ----------------------------------------


def clamp(value, low=-1.0, high=1.0):
   return max(low, min(high, value))




def safe_float(value, default=None):
   try:
       if value is None:
           return default
       value = float(value)
       if math.isnan(value) or math.isinf(value):
           return default
       return value
   except Exception:
       return default




def round_or_none(value, digits=3):
   value = safe_float(value)
   if value is None:
       return None
   return round(value, digits)




def normalize_ticker(ticker):
   return str(ticker).strip().upper().replace("$", "-").replace(".", "-")




def load_tickers(filename=TICKER_FILE):
   with open(filename, "r", encoding="utf-8") as st:
       tickers = [normalize_ticker(t) for t in st.read().split()]


   cleaned = []
   seen = set()


   for ticker in tickers:
       if not ticker or ticker in seen:
           continue
       seen.add(ticker)
       cleaned.append(ticker)


   return cleaned




def is_valid_security(ticker):
   if not ticker:
       return False
   if len(ticker) > 10:
       return False
   if any(ch.isspace() for ch in ticker):
       return False
   return True




def pct_change(current, old):
   current = safe_float(current)
   old = safe_float(old)


   if current is None or old in (None, 0):
       return None


   return (current - old) / old




# ----------------------------------------
# External data
# ----------------------------------------


def finnhub_get(endpoint, params):
   if not FINNHUB_API_KEY:
       return None


   params = dict(params)
   params["token"] = FINNHUB_API_KEY


   url = f"https://finnhub.io/api/v1/{endpoint}"


   try:
       r = requests.get(url, params=params, timeout=15)
       r.raise_for_status()
       return r.json()
   except Exception:
       return None




def get_price_data(stock):
   try:
       hist = stock.history(period="1y", auto_adjust=True)
   except Exception:
       return None


   if hist.empty or "Close" not in hist.columns:
       return None


   closes = hist["Close"].dropna()


   if len(closes) < 30:
       return None


   current = float(closes.iloc[-1])
   high_52w = float(closes.max())
   low_52w = float(closes.min())
   daily_returns = closes.pct_change().dropna()


   def chg(days):
       if len(closes) > days:
           return pct_change(current, closes.iloc[-days])
       return None


   volatility = None
   if not daily_returns.empty:
       volatility = float(daily_returns.std()) * math.sqrt(252)


   return {
       "Price": current,
       "M1": chg(22),
       "M3": chg(66),
       "M6": chg(126),
       "Drawdown": pct_change(current, high_52w),
       "FromLow": pct_change(current, low_52w),
       "Volatility": volatility,
   }




def get_yfinance_info(stock):
   try:
       return stock.info or {}
   except Exception:
       return {}




def get_finnhub_recommendations(ticker):
   data = finnhub_get("stock/recommendation", {"symbol": ticker})


   if not data:
       return None


   latest = data[0]
   strong_buy = latest.get("strongBuy", 0) or 0
   buy = latest.get("buy", 0) or 0
   hold = latest.get("hold", 0) or 0
   sell = latest.get("sell", 0) or 0
   strong_sell = latest.get("strongSell", 0) or 0


   total = strong_buy + buy + hold + sell + strong_sell


   if total == 0:
       return None


   score = (
       (strong_buy * 1.0) +
       (buy * 0.55) +
       (hold * 0.0) -
       (sell * 0.55) -
       (strong_sell * 1.0)
   ) / total


   return {
       "score": clamp(score),
       "count": total,
       "source": "finnhub",
   }




def get_yfinance_analyst_score(info):
   key = str(info.get("recommendationKey") or "").lower()
   count = safe_float(info.get("numberOfAnalystOpinions"), 0) or 0


   mapping = {
       "strong_buy": 1.0,
       "buy": 0.55,
       "hold": 0.0,
       "underperform": -0.45,
       "sell": -0.8,
   }


   if key not in mapping:
       return None


   return {
       "score": mapping[key],
       "count": count,
       "source": "yfinance",
   }




def get_analyst_score(ticker, info):
   return get_finnhub_recommendations(ticker) or get_yfinance_analyst_score(info) or {
       "score": 0.0,
       "count": 0,
       "source": "missing",
   }




def get_news_sentiment(ticker):
   sentiment = finnhub_get("news-sentiment", {"symbol": ticker})


   if not sentiment:
       return 0.0


   bullish = safe_float(sentiment.get("bullishPercent"), 0) or 0
   bearish = safe_float(sentiment.get("bearishPercent"), 0) or 0


   return clamp(bullish - bearish)




# ----------------------------------------
# Scoring
# ----------------------------------------


def target_upside_score(price, info):
   price = safe_float(price)
   target = safe_float(info.get("targetMeanPrice"))


   if price in (None, 0) or target is None:
       return 0.0, None


   upside = (target - price) / price
   return clamp(upside / 0.35), upside




def trend_score(price_data):
   m1 = safe_float(price_data.get("M1"), 0) or 0
   m3 = safe_float(price_data.get("M3"), 0) or 0
   m6 = safe_float(price_data.get("M6"), 0) or 0
   drawdown = safe_float(price_data.get("Drawdown"), 0) or 0


   raw = (0.45 * m1) + (0.35 * m3) + (0.20 * m6)


   # Being far below highs is useful for sell pressure, but do not let it
   # automatically make something a buy just because it bounced for one month.
   if drawdown < -0.25 and raw > 0:
       raw *= 0.65


   return clamp(raw / 0.25)




def quality_score(info):
   score = 0.0


   market_cap = safe_float(info.get("marketCap"))
   profit_margin = safe_float(info.get("profitMargins"))
   operating_margin = safe_float(info.get("operatingMargins"))
   revenue_growth = safe_float(info.get("revenueGrowth"))
   earnings_growth = safe_float(info.get("earningsGrowth"))
   debt_to_equity = safe_float(info.get("debtToEquity"))
   beta = safe_float(info.get("beta"))
   trailing_pe = safe_float(info.get("trailingPE"))
   forward_pe = safe_float(info.get("forwardPE"))


   if market_cap is not None:
       if market_cap >= 100_000_000_000:
           score += 0.20
       elif market_cap >= 10_000_000_000:
           score += 0.12
       elif market_cap < 2_000_000_000:
           score -= 0.18


   if profit_margin is not None:
       if profit_margin > 0.18:
           score += 0.25
       elif profit_margin > 0.03:
           score += 0.12
       elif profit_margin < 0:
           score -= 0.25


   if operating_margin is not None:
       if operating_margin > 0.15:
           score += 0.12
       elif operating_margin < 0:
           score -= 0.12


   if revenue_growth is not None:
       if revenue_growth > 0.12:
           score += 0.15
       elif revenue_growth > 0:
           score += 0.07
       elif revenue_growth < -0.05:
           score -= 0.15


   if earnings_growth is not None:
       if earnings_growth > 0.10:
           score += 0.15
       elif earnings_growth < -0.10:
           score -= 0.15


   if debt_to_equity is not None and debt_to_equity > 180:
       score -= 0.12


   if beta is not None and beta > 2.0:
       score -= 0.10


   valuation_pe = forward_pe if forward_pe is not None else trailing_pe


   if valuation_pe is not None:
       if 8 <= valuation_pe <= 35:
           score += 0.10
       elif valuation_pe < 0 or valuation_pe > 90:
           score -= 0.10


   return clamp(score)




def risk_score(price_data, info, ticker):
   volatility = safe_float(price_data.get("Volatility"), 0) or 0
   drawdown = abs(safe_float(price_data.get("Drawdown"), 0) or 0)
   beta = safe_float(info.get("beta"), 1) or 1
   market_cap = safe_float(info.get("marketCap"))


   score = 20
   score += volatility * 55
   score += drawdown * 30


   if beta > 1:
       score += (beta - 1) * 10


   if market_cap is not None and market_cap < 2_000_000_000:
       score += 12


   if ticker in KNOWN_INVERSE_OR_LEVERAGED:
       score += 25


   return max(0, min(100, score))




def build_flags(ticker, price_data, info, analyst):
   flags = []


   quote_type = str(info.get("quoteType") or "").upper()
   market_cap = safe_float(info.get("marketCap"))
   volatility = safe_float(price_data.get("Volatility"))
   drawdown = safe_float(price_data.get("Drawdown"))
   beta = safe_float(info.get("beta"))
   profit_margin = safe_float(info.get("profitMargins"))
   revenue_growth = safe_float(info.get("revenueGrowth"))
   earnings_growth = safe_float(info.get("earningsGrowth"))


   if ticker in ETF_LIKE or quote_type in {"ETF", "MUTUALFUND"}:
       flags.append("ETF/not a company")


   if ticker in KNOWN_INVERSE_OR_LEVERAGED:
       flags.append("leveraged/inverse")


   if market_cap is not None and market_cap < 2_000_000_000:
       flags.append("small cap")


   if volatility is not None and volatility >= 0.80:
       flags.append("very high volatility")
   elif volatility is not None and volatility >= 0.50:
       flags.append("high volatility")


   if drawdown is not None and drawdown <= -0.35:
       flags.append("deep drawdown")


   if beta is not None and beta >= 2:
       flags.append("high beta")


   if analyst.get("count", 0) == 0:
       flags.append("limited analyst data")


   if profit_margin is not None and profit_margin < 0:
       flags.append("negative margins")


   if revenue_growth is not None and revenue_growth < 0:
       flags.append("shrinking revenue")


   if earnings_growth is not None and earnings_growth < 0:
       flags.append("falling earnings")


   return flags




def confidence_score(info, analyst, sentiment, price_data):
   score = 35


   if analyst.get("count", 0) >= 5:
       score += 20
   elif analyst.get("count", 0) > 0:
       score += 10


   if sentiment != 0:
       score += 10


   for key in ["profitMargins", "revenueGrowth", "marketCap", "targetMeanPrice"]:
       if info.get(key) is not None:
           score += 7


   if price_data.get("M1") is not None and price_data.get("M3") is not None:
       score += 10


   return max(0, min(100, score))




def compute_scores(ticker, price_data, info, analyst, sentiment):
   trend = trend_score(price_data)
   quality = quality_score(info)
   target_score, target_upside = target_upside_score(price_data.get("Price"), info)
   risk = risk_score(price_data, info, ticker)
   analyst_score = analyst.get("score", 0) or 0


   volatility = safe_float(price_data.get("Volatility"), 0) or 0
   drawdown = abs(safe_float(price_data.get("Drawdown"), 0) or 0)


   # BuyScore means "good long candidate", not "stock went up recently".
   buy = 50
   buy += analyst_score * 20
   buy += quality * 18
   buy += target_score * 14
   buy += trend * 12
   buy += sentiment * 8
   buy -= max(0, volatility - 0.45) * 18
   buy -= max(0, drawdown - 0.25) * 10


   # SellScore means "bearish/avoid candidate", not merely "volatile".
   sell = 50
   sell += max(0, -analyst_score) * 22
   sell += max(0, -quality) * 18
   sell += max(0, -trend) * 16
   sell += max(0, -target_score) * 12
   sell += max(0, -sentiment) * 8
   sell += max(0, drawdown - 0.20) * 18
   sell += max(0, volatility - 0.65) * 8


   # Inverse/leveraged ETFs are risky instruments, but they should not be
   # listed as "strong sells" next to companies unless the user asked about ETFs.
   if ticker in KNOWN_INVERSE_OR_LEVERAGED:
       buy -= 18
       sell -= 10


   buy = max(0, min(100, buy))
   sell = max(0, min(100, sell))


   if buy >= 72 and buy >= sell + 10 and risk < 75:
       rating = "STRONG_BUY_CANDIDATE"
   elif buy >= 62 and buy >= sell + 5:
       rating = "BUY_CANDIDATE"
   elif sell >= 68 and sell >= buy + 8:
       rating = "SELL_CANDIDATE"
   elif risk >= 75 and buy < 62:
       rating = "SPECULATIVE_AVOID"
   else:
       rating = "HOLD_OR_WATCH"


   return {
       "BuyScore": round(buy, 2),
       "SellScore": round(sell, 2),
       "RiskScore": round(risk, 2),
       "TrendScore": round(trend, 3),
       "QualityScore": round(quality, 3),
       "AnalystScore": round(analyst_score, 3),
       "SentimentScore": round(sentiment, 3),
       "TargetUpside": round_or_none(target_upside, 3),
       "Rating": rating,
   }




def explain_row(price_data, scores, flags):
   parts = [
       f"M1={round_or_none(price_data.get('M1'), 3)}",
       f"M3={round_or_none(price_data.get('M3'), 3)}",
       f"M6={round_or_none(price_data.get('M6'), 3)}",
       f"DD={round_or_none(price_data.get('Drawdown'), 3)}",
       f"Vol={round_or_none(price_data.get('Volatility'), 3)}",
       f"A={scores['AnalystScore']}",
       f"S={scores['SentimentScore']}",
       f"Q={scores['QualityScore']}",
       f"Tgt={scores['TargetUpside']}",
   ]


   if flags:
       parts.append("Flags=" + "/".join(flags[:4]))


   return ";".join(parts)




def analyze_stock(ticker):
   ticker = normalize_ticker(ticker)


   if not is_valid_security(ticker):
       return None


   stock = yf.Ticker(ticker)
   price_data = get_price_data(stock)


   if not price_data:
       return None


   info = get_yfinance_info(stock)
   analyst = get_analyst_score(ticker, info)
   sentiment = get_news_sentiment(ticker)
   scores = compute_scores(ticker, price_data, info, analyst, sentiment)
   flags = build_flags(ticker, price_data, info, analyst)
   confidence = confidence_score(info, analyst, sentiment, price_data)


   market_cap = safe_float(info.get("marketCap"))


   return {
       "Ticker": ticker,
       "Name": info.get("shortName") or info.get("longName") or ticker,
       "QuoteType": info.get("quoteType"),
       "Rating": scores["Rating"],
       "BuyScore": scores["BuyScore"],
       "SellScore": scores["SellScore"],
       "RiskScore": scores["RiskScore"],
       "Confidence": confidence,
       "Price": round_or_none(price_data.get("Price"), 2),
       "MCapB": round_or_none(market_cap / 1_000_000_000 if market_cap is not None else None, 2),
       "M1": round_or_none(price_data.get("M1"), 3),
       "M3": round_or_none(price_data.get("M3"), 3),
       "M6": round_or_none(price_data.get("M6"), 3),
       "Drawdown": round_or_none(price_data.get("Drawdown"), 3),
       "Volatility": round_or_none(price_data.get("Volatility"), 3),
       "AnalystScore": scores["AnalystScore"],
       "AnalystCount": analyst.get("count", 0),
       "AnalystSource": analyst.get("source"),
       "SentimentScore": scores["SentimentScore"],
       "QualityScore": scores["QualityScore"],
       "TrendScore": scores["TrendScore"],
       "TargetUpside": scores["TargetUpside"],
       "Flags": ", ".join(flags),
       "Why": explain_row(price_data, scores, flags),
   }




# ----------------------------------------
# Main CSV Pipeline
# ----------------------------------------


def latest_market_day():
   nyse = mcal.get_calendar("NYSE")
   today = datetime.now().date()
   start = today - timedelta(days=10)


   schedule = nyse.schedule(start_date=start, end_date=today)


   if schedule.empty:
       return today


   return list(schedule.index.date)[-1]




def cleanup_old_files(keep=5):
   files = [
       f for f in os.listdir(BASE_DIR)
       if f.startswith(OUTPUT_PREFIX) and f.endswith(OUTPUT_SUFFIX)
   ]


   dated = []


   for filename in files:
       date_part = filename.replace(OUTPUT_PREFIX, "").replace(OUTPUT_SUFFIX, "")
       try:
           dated.append((datetime.strptime(date_part, "%Y-%m-%d").date(), filename))
       except Exception:
           continue


   dated.sort(key=lambda x: x[0], reverse=True)


   for _, filename in dated[keep:]:
       try:
           os.remove(BASE_DIR / filename)
           print(f"Deleted old file: {filename}")
       except Exception as exc:
           print(f"Could not delete {filename}: {exc}")




def generate_csv(run_date=None):
   run_date = run_date or latest_market_day()
   filename = f"{OUTPUT_PREFIX}{run_date}{OUTPUT_SUFFIX}"


   print(f"Generating {filename}...")


   tickers = load_tickers()
   results = []


   for index, ticker in enumerate(tickers, start=1):
       try:
           row = analyze_stock(ticker)
           if row:
               results.append(row)
       except Exception as exc:
           print(f"Failed {ticker}: {exc}")


       if index % 25 == 0:
           print(f"Analyzed {index}/{len(tickers)}")


       time.sleep(0.02)


   if not results:
       print("No results generated.")
       return None


   df = pd.DataFrame(results)


   # Keep the full analyzed universe. The prompt compressor decides how much
   # to send to the model, so we do not throw away useful candidates here.
   df = df.sort_values(
       by=["BuyScore", "Confidence", "SellScore"],
       ascending=[False, False, True],
   )


   df.to_csv(BASE_DIR / filename, index=False)
   print(f"Saved: {filename}")


   cleanup_old_files(keep=5)
   return filename




def make_current_csv():
   generate_csv()
   print("Done. The latest stock_analysis CSV is ready for Stocking Stanley.")




if __name__ == "__main__":
   make_current_csv()
