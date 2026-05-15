import math
from datetime import datetime, timezone


import yfinance as yf




TRADING_DAYS = {
   "one_week": 5,
   "one_month": 22,
   "three_month": 66,
   "six_month": 126,
}




KNOWN_INVERSE_OR_LEVERAGED = {
   "SQQQ", "TQQQ", "SOXS", "SOXL", "SPXS", "SPXL", "UVXY", "SVXY"
}




def normalize_ticker(ticker):
   return str(ticker).strip().upper().replace("$", "-").replace(".", "-")




def safe_get(data, key, default=None):
   value = data.get(key, default) if isinstance(data, dict) else default


   if value in ("", "None", "nan"):
       return default


   return value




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




def pct_change(current, old):
   current = safe_float(current)
   old = safe_float(old)


   if current is None or old in (None, 0):
       return None


   return round(((current - old) / old) * 100, 2)




def round_or_none(value, digits=2):
   value = safe_float(value)
   if value is None:
       return None
   return round(value, digits)




def compact_market_cap(value):
   value = safe_float(value)


   if value is None:
       return None


   if value >= 1_000_000_000_000:
       return f"{value / 1_000_000_000_000:.2f}T"
   if value >= 1_000_000_000:
       return f"{value / 1_000_000_000:.2f}B"
   if value >= 1_000_000:
       return f"{value / 1_000_000:.2f}M"


   return str(int(value))




def get_history_metrics(stock):
   hist = stock.history(period="1y", auto_adjust=True)


   if hist.empty or "Close" not in hist.columns:
       return {}


   closes = hist["Close"].dropna()


   if closes.empty:
       return {}


   current = float(closes.iloc[-1])
   metrics = {
       "current_price": round(current, 2),
   }


   for label, days in TRADING_DAYS.items():
       if len(closes) > days:
           metrics[f"{label}_change_pct"] = pct_change(current, closes.iloc[-days])


   high_52w = float(closes.max())
   low_52w = float(closes.min())


   metrics["drawdown_from_52w_high_pct"] = pct_change(current, high_52w)
   metrics["distance_from_52w_low_pct"] = pct_change(current, low_52w)


   daily_returns = closes.pct_change().dropna()


   if not daily_returns.empty:
       metrics["annualized_volatility_pct"] = round(float(daily_returns.std()) * math.sqrt(252) * 100, 2)


   return metrics




def build_flags(ticker, info, history):
   flags = []


   quote_type = str(safe_get(info, "quoteType", "")).upper()
   market_cap = safe_float(safe_get(info, "marketCap"))
   beta = safe_float(safe_get(info, "beta"))
   volatility = safe_float(history.get("annualized_volatility_pct"))
   analyst_count = safe_float(safe_get(info, "numberOfAnalystOpinions"))
   profit_margin = safe_float(safe_get(info, "profitMargins"))
   revenue_growth = safe_float(safe_get(info, "revenueGrowth"))
   earnings_growth = safe_float(safe_get(info, "earningsGrowth"))


   if quote_type and quote_type != "EQUITY":
       flags.append(f"not_common_stock:{quote_type.lower()}")


   if ticker in KNOWN_INVERSE_OR_LEVERAGED:
       flags.append("leveraged_or_inverse_etf")


   if market_cap is not None and market_cap < 2_000_000_000:
       flags.append("small_cap")


   if volatility is not None and volatility >= 80:
       flags.append("very_high_volatility")
   elif volatility is not None and volatility >= 50:
       flags.append("high_volatility")


   if beta is not None and beta >= 2:
       flags.append("high_beta")


   if analyst_count in (None, 0):
       flags.append("limited_analyst_data")


   if profit_margin is not None and profit_margin < 0:
       flags.append("negative_profit_margin")


   if revenue_growth is not None and revenue_growth < 0:
       flags.append("shrinking_revenue")


   if earnings_growth is not None and earnings_growth < 0:
       flags.append("negative_earnings_growth")


   return flags




def pull_data(ticker):
   """
   Return usable stock data for the LLM.


   Old bug: this function printed a dict and returned None, so the second AI prompt
   received mostly empty stock data. This version returns a compact dict.
   """
   ticker = normalize_ticker(ticker)
   stock = yf.Ticker(ticker)


   try:
       info = stock.info or {}
   except Exception:
       info = {}


   history = get_history_metrics(stock)


   current_price = safe_float(
       safe_get(info, "currentPrice", safe_get(info, "regularMarketPrice", history.get("current_price")))
   )


   target_mean = safe_float(safe_get(info, "targetMeanPrice"))
   target_upside_pct = None


   if current_price not in (None, 0) and target_mean is not None:
       target_upside_pct = round(((target_mean - current_price) / current_price) * 100, 2)


   raw_market_cap = safe_float(safe_get(info, "marketCap"))


   result = {
       "ticker": ticker,
       "name": safe_get(info, "longName", safe_get(info, "shortName", ticker)),
       "quote_type": safe_get(info, "quoteType"),
       "exchange": safe_get(info, "exchange"),
       "currency": safe_get(info, "currency"),
       "price": round_or_none(current_price),
       "day_change_pct": round_or_none(safe_get(info, "regularMarketChangePercent")),
       "market_cap": compact_market_cap(raw_market_cap),
       "market_cap_raw": raw_market_cap,
       "valuation": {
           "trailing_pe": round_or_none(safe_get(info, "trailingPE")),
           "forward_pe": round_or_none(safe_get(info, "forwardPE")),
           "price_to_sales": round_or_none(safe_get(info, "priceToSalesTrailing12Months")),
           "price_to_book": round_or_none(safe_get(info, "priceToBook")),
           "peg_ratio": round_or_none(safe_get(info, "pegRatio")),
       },
       "profitability": {
           "profit_margins_pct": round_or_none(safe_float(safe_get(info, "profitMargins"), 0) * 100),
           "gross_margins_pct": round_or_none(safe_float(safe_get(info, "grossMargins"), 0) * 100),
           "operating_margins_pct": round_or_none(safe_float(safe_get(info, "operatingMargins"), 0) * 100),
           "return_on_equity_pct": round_or_none(safe_float(safe_get(info, "returnOnEquity"), 0) * 100),
           "revenue_growth_pct": round_or_none(safe_float(safe_get(info, "revenueGrowth"), 0) * 100),
           "earnings_growth_pct": round_or_none(safe_float(safe_get(info, "earningsGrowth"), 0) * 100),
       },
       "risk": {
           "beta": round_or_none(safe_get(info, "beta")),
           "debt_to_equity": round_or_none(safe_get(info, "debtToEquity")),
           "current_ratio": round_or_none(safe_get(info, "currentRatio")),
       },
       "analyst": {
           "recommendation_key": safe_get(info, "recommendationKey"),
           "target_mean_price": round_or_none(target_mean),
           "target_upside_pct": target_upside_pct,
           "number_of_analyst_opinions": safe_get(info, "numberOfAnalystOpinions"),
       },
       "history": history,
       "flags": build_flags(ticker, info, history),
       "pulled_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
   }


   return result




if __name__ == "__main__":
   import json


   print(json.dumps(pull_data("AAPL"), indent=2))