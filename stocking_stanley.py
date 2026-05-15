import json
import os
import re
from pathlib import Path


from dotenv import load_dotenv
from groq import Groq


from csv_files_to_variable import make_cftv_file, make_prompt_context
from pull_stock_info import pull_data, normalize_ticker




load_dotenv()


MODEL = os.getenv("STAN_MODEL", "llama-3.1-8b-instant")
GROQ_API_KEY = os.getenv("GROQ_API_KEY")
MAX_PROMPT_CHARS = 10000
MAX_DETAILED_STOCKS = 5


if not GROQ_API_KEY:
   raise RuntimeError("Missing GROQ_API_KEY in your environment/.env file.")


client = Groq(api_key=GROQ_API_KEY)




BASE_DIR = Path(__file__).resolve().parent
CONTEXT_FILE = BASE_DIR / "stan_context.txt"
TICKER_FILE = BASE_DIR / "stan_tickers.txt"




with open(CONTEXT_FILE, "r", encoding="utf-8") as sc:
   BASE_CONTEXT = sc.read().strip()




# ----------------------------------------
# Local ticker + intent helpers
# ----------------------------------------


def load_valid_tickers():
   with open(TICKER_FILE, "r", encoding="utf-8") as st:
       tickers = [normalize_ticker(t) for t in st.read().split()]


   valid = []
   seen = set()


   for ticker in tickers:
       if ticker and ticker not in seen:
           seen.add(ticker)
           valid.append(ticker)


   return valid




VALID_TICKERS = load_valid_tickers()
VALID_TICKER_SET = set(VALID_TICKERS)




COMMON_NAME_TO_TICKER = {
   "APPLE": "AAPL",
   "NVIDIA": "NVDA",
   "TESLA": "TSLA",
   "AMAZON": "AMZN",
   "MICROSOFT": "MSFT",
   "META": "META",
   "FACEBOOK": "META",
   "GOOGLE": "GOOGL",
   "ALPHABET": "GOOGL",
   "AMD": "AMD",
   "INTEL": "INTC",
   "NETFLIX": "NFLX",
   "DISNEY": "DIS",
   "PALANTIR": "PLTR",
   "COINBASE": "COIN",
}




BROAD_SCREEN_WORDS = {
   "top", "best", "worst", "strong", "strongest", "buy", "sell", "selling",
   "hold", "immediately", "recommend", "recommendation", "pick", "picks",
}




LEVERAGED_OR_INVERSE = {"SQQQ", "TQQQ", "SOXS", "SOXL", "SPXS", "SPXL", "UVXY", "SVXY"}




def is_broad_screen_request(prompt):
   text = prompt.lower()
   return (
       any(word in text for word in ["top", "best", "worst", "strongest", "strong"])
       and any(word in text for word in ["buy", "sell", "hold", "picks", "recommend"])
   ) or (
       "what should" in text and any(word in text for word in ["buy", "sell"])
   )




def user_explicitly_asked_for_etfs(prompt):
   text = prompt.lower()
   return any(word in text for word in ["etf", "etfs", "fund", "index fund", "leveraged", "inverse"])




def extract_requested_tickers(prompt):
   prompt_upper = prompt.upper()
   found = []


   # Exact ticker-looking tokens.
   for token in re.findall(r"\b[A-Z][A-Z0-9.-]{0,9}\b", prompt_upper):
       ticker = normalize_ticker(token)
       if ticker in VALID_TICKER_SET and ticker not in found:
           found.append(ticker)


   # Common company names.
   for name, ticker in COMMON_NAME_TO_TICKER.items():
       if re.search(rf"\b{re.escape(name)}\b", prompt_upper) and ticker in VALID_TICKER_SET and ticker not in found:
           found.append(ticker)


   return found[:5]




def latest_candidates_from_screen(max_each=7, include_etfs=False):
   payload = make_cftv_file(max_days=1, max_per_side=max_each)
   days = payload.get("days", {})


   if not days:
       return [], []


   latest_date = sorted(days.keys())[-1]
   latest = days[latest_date]


   def rows_to_dicts(cols, rows):
       out = []
       for row in rows:
           item = dict(zip(cols, row))
           ticker = item.get("Ticker")
           flags = str(item.get("Flags") or "").lower()


           if not include_etfs and ticker in LEVERAGED_OR_INVERSE:
               continue
           if not include_etfs and "leveraged/inverse" in flags:
               continue


           out.append(item)
       return out


   buys = rows_to_dicts(latest.get("b_cols", []), latest.get("b", []))
   sells = rows_to_dicts(latest.get("s_cols", []), latest.get("s", []))


   return buys, sells




def choose_tickers_for_broad_question(prompt):
   buys, sells = latest_candidates_from_screen(
       max_each=7,
       include_etfs=user_explicitly_asked_for_etfs(prompt),
   )


   tickers = []


   for item in buys + sells:
       ticker = item.get("Ticker")
       if ticker and ticker in VALID_TICKER_SET and ticker not in tickers:
           tickers.append(ticker)


   return tickers[:MAX_DETAILED_STOCKS]




def ask_ai_for_tickers(prompt):
   valid_tickers_text = ",".join(VALID_TICKERS)


   first_prompt = f"""
User question:
{prompt}


Valid tickers:
{valid_tickers_text}


Return ONLY 1-5 ticker symbols separated by commas. No explanation.
""".strip()


   response = client.chat.completions.create(
       model=MODEL,
       temperature=0.0,
       messages=[
           {"role": "system", "content": BASE_CONTEXT},
           {"role": "user", "content": first_prompt},
       ],
   )


   raw = response.choices[0].message.content.strip()
   tickers = []


   for token in raw.split(","):
       ticker = normalize_ticker(token)
       if ticker in VALID_TICKER_SET and ticker not in tickers:
           tickers.append(ticker)


   return tickers[:5]




# ----------------------------------------
# Data + prompt builders
# ----------------------------------------


def get_detailed_stock_data(tickers):
   data = []


   for ticker in tickers[:MAX_DETAILED_STOCKS]:
       try:
           pulled = pull_data(ticker)
           if pulled:
               data.append(pulled)
       except Exception:
           # Do not expose backend problems to the user. Missing data just lowers confidence.
           continue


   return data




def compact_json(data, max_chars):
   text = json.dumps(data, separators=(",", ":"), default=str)


   if len(text) <= max_chars:
       return text


   # For detailed stock data, dropping the longest names/metadata is better than
   # randomly cutting off the prompt.
   if isinstance(data, list):
       trimmed = data[:]
       while trimmed and len(json.dumps(trimmed, separators=(",", ":"), default=str)) > max_chars:
           trimmed.pop()
       return json.dumps(trimmed, separators=(",", ":"), default=str)


   return text[:max_chars]




def build_second_prompt(user_prompt, selected_tickers, detailed_data, screen_context):
   data_budget = 3500
   screen_budget = 2000


   detailed_json = compact_json(detailed_data, data_budget)
   screen_json = screen_context[:screen_budget]


   prompt = f"""
User question:
{user_prompt}


Selected tickers for this answer:
{','.join(selected_tickers)}


Compact screening context:
{screen_json}


Detailed stock data:
{detailed_json}


Answer rules:
- Use the detailed stock data first and the screening context second.
- For top buy/sell questions, compare the candidates against each other.
- Do not expose raw internal scores, raw ratings, backend field names, or compressed values.
- Do not call a stock a strong buy if the only support is momentum.
- Do not call a stock a strong sell if the only issue is volatility.
- If the data is mixed or thin, say watch/hold/avoid instead of overclaiming.
- Keep the answer clear and short.
""".strip()


   if len(prompt) > MAX_PROMPT_CHARS:
       overflow = len(prompt) - MAX_PROMPT_CHARS
       screen_json = screen_json[:-overflow] if overflow < len(screen_json) else "{}"
       prompt = f"""
User question:
{user_prompt}


Selected tickers for this answer:
{','.join(selected_tickers)}


Compact screening context:
{screen_json}


Detailed stock data:
{detailed_json}


Answer rules:
- Use the detailed stock data first and the screening context second.
- Do not expose raw internal scores, raw ratings, backend field names, or compressed values.
- Do not overclaim. Use watch/hold/avoid when evidence is mixed or thin.
""".strip()


   return prompt




# ====================
# Prompt the AI System
# ====================
def stan_prompt(prompt):
   explicit_tickers = extract_requested_tickers(prompt)


   if explicit_tickers:
       selected_tickers = explicit_tickers
   elif is_broad_screen_request(prompt):
       selected_tickers = choose_tickers_for_broad_question(prompt)
   else:
       selected_tickers = ask_ai_for_tickers(prompt)


   if not selected_tickers:
       return "I could not identify any valid tickers to analyze from that question. Try naming 1-5 tickers."


   screen_context = make_prompt_context(max_chars=2500)
   detailed_data = get_detailed_stock_data(selected_tickers)


   second_prompt = build_second_prompt(
       user_prompt=prompt,
       selected_tickers=selected_tickers,
       detailed_data=detailed_data,
       screen_context=screen_context,
   )


   response = client.chat.completions.create(
       model=MODEL,
       temperature=0.15,
       messages=[
           {"role": "system", "content": BASE_CONTEXT},
           {"role": "user", "content": second_prompt},
       ],
   )


   return response.choices[0].message.content.strip()




if __name__ == "__main__":
   print(
       stan_prompt(
           "Name the top three stocks you would consider buying immediately and the top three you would consider selling immediately."
       )
   )
