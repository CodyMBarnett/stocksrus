import json
import os
from pathlib import Path


import pandas as pd




BASE_DIR = Path(__file__).resolve().parent
PREFIX = "stock_analysis_"
SUFFIX = ".csv"


BUY_COLUMNS = [
   "Ticker", "Name", "Rating", "BuyScore", "SellScore", "RiskScore", "Confidence",
   "MCapB", "M1", "M3", "Drawdown", "Volatility", "AnalystScore", "SentimentScore",
   "QualityScore", "TargetUpside", "Flags",
]


SELL_COLUMNS = [
   "Ticker", "Name", "Rating", "SellScore", "BuyScore", "RiskScore", "Confidence",
   "MCapB", "M1", "M3", "Drawdown", "Volatility", "AnalystScore", "SentimentScore",
   "QualityScore", "TargetUpside", "Flags",
]




def recent_csv_files(max_days=5):
   csv_files = [
       f for f in os.listdir(BASE_DIR)
       if f.startswith(PREFIX) and f.endswith(SUFFIX)
   ]


   csv_files = sorted(csv_files)[-max_days:]
   return csv_files




def clean_text(value, max_len=42):
   if pd.isna(value):
       return ""


   value = str(value).replace("\n", " ").strip()


   if len(value) > max_len:
       return value[:max_len - 3] + "..."


   return value




def round_numeric_columns(df):
   for col in df.columns:
       if pd.api.types.is_numeric_dtype(df[col]):
           df[col] = df[col].round(3)
   return df




def compact_rows(df, columns):
   existing_columns = [col for col in columns if col in df.columns]
   out = df[existing_columns].copy()


   if "Name" in out.columns:
       out["Name"] = out["Name"].apply(lambda x: clean_text(x, 30))


   if "Flags" in out.columns:
       out["Flags"] = out["Flags"].apply(lambda x: clean_text(x, 55))


   out = round_numeric_columns(out)
   out = out.where(pd.notnull(out), None)


   return existing_columns, out.values.tolist()




def make_cftv_file(max_days=3, max_per_side=7):
   """
   Build a compact context payload for the LLM.


   The old version only included Ticker/Rating/Score/Why and sorted sells by the
   same buy score. This version sends separate buy and sell candidate lists with
   enough fields for the AI to make a real comparison while staying prompt-safe.
   """
   payload = {
       "legend": (
           "Internal screening data. Scores are not final truth. "
           "M1/M3/Drawdown/Volatility are decimals; 0.10 means 10%. "
           "Buy candidates should have high BuyScore, decent confidence, not just momentum. "
           "Sell candidates should have high SellScore from weakness, not merely volatility."
       ),
       "days": {},
   }


   for filename in recent_csv_files(max_days=max_days):
       date_key = filename.replace(PREFIX, "").replace(SUFFIX, "")


       try:
           df = pd.read_csv(BASE_DIR / filename)
       except Exception:
           continue


       if df.empty:
           continue


       for needed in ["BuyScore", "SellScore", "RiskScore", "Confidence"]:
           if needed not in df.columns:
               df[needed] = 0


       # Avoid using inverse ETFs as company-style strong buys/sells unless the
       # final prompt explicitly asks about ETFs. Keep them available but lower.
       flags = df.get("Flags", pd.Series([""] * len(df))).fillna("").astype(str).str.lower()
       non_inverse = df[~flags.str.contains("leveraged/inverse", regex=False)].copy()


       if non_inverse.empty:
           non_inverse = df.copy()


       buy_df = non_inverse.sort_values(
           by=["BuyScore", "Confidence", "RiskScore"],
           ascending=[False, False, True],
       ).head(max_per_side)


       sell_df = non_inverse.sort_values(
           by=["SellScore", "Confidence", "BuyScore"],
           ascending=[False, False, True],
       ).head(max_per_side)


       b_cols, b_rows = compact_rows(buy_df, BUY_COLUMNS)
       s_cols, s_rows = compact_rows(sell_df, SELL_COLUMNS)


       payload["days"][date_key] = {
           "b_cols": b_cols,
           "b": b_rows,
           "s_cols": s_cols,
           "s": s_rows,
       }


   return payload




def make_prompt_context(max_chars=9000):
   """Return JSON that is small enough for the prompt budget."""
   max_days = 3
   max_per_side = 7


   while True:
       payload = make_cftv_file(max_days=max_days, max_per_side=max_per_side)
       text = json.dumps(payload, separators=(",", ":"))


       if len(text) <= max_chars:
           return text


       if max_per_side > 4:
           max_per_side -= 1
       elif max_days > 1:
           max_days -= 1
       else:
           return text[:max_chars]




if __name__ == "__main__":
   print(make_prompt_context())