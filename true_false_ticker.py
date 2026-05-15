import re
import yfinance as yf




YAHOO_TICKER_RE = re.compile(r"^[A-Z0-9][A-Z0-9.-]{0,9}$")




def normalize_ticker(ticker):
   """Convert a user/source ticker into Yahoo Finance's usual format."""
   return str(ticker).strip().upper().replace("$", "-").replace(".", "-")




def ticker_exists(ticker):
   """Return True only when Yahoo Finance can return recent price history."""
   ticker = normalize_ticker(ticker)


   if not ticker or not YAHOO_TICKER_RE.match(ticker):
       return False


   try:
       stock = yf.Ticker(ticker)
       data = stock.history(period="5d", auto_adjust=True)
       return not data.empty
   except Exception:
       return False




if __name__ == "__main__":
   print(ticker_exists("DDDDD"))
   print(ticker_exists("BRK-B"))