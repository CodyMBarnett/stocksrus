from datetime import datetime
import random
from stocking_stanley import stan_prompt
from buy_sell_hold_info_grabber import make_current_csv

def generate_ai_page_prompts(user_name="User"):
   # Update information
   make_current_csv()



   # Choose greeting
   with open("greetings.txt", "r", encoding="utf-8") as gf:
       greetings = [
           line.strip()
           for line in gf.readlines()
           if line.strip()
       ]
   greeting = random.choice(greetings)




   # AI Prompts
   prompt_1_response = stan_prompt(
       "What are the top 3 strongest buy opportunities right now?"
   )


   prompt_2_response = stan_prompt(
       "What are the top 3 strongest sell opportunities right now?"
   )


   prompt_3_response = stan_prompt(
       "What stocks are worth watching closely this week?"
   )

   # Fix AIs poor formatting
   def clean_text(text):
       text = str(text)
       # Convert literal \n into real newlines
       text = text.replace("\\n", "\n")
       # Decode escaped unicode/formatting if needed
       text = text.encode("utf-8").decode("unicode_escape")
       # Remove outer wrapping quotes only
       if (
           len(text) >= 2 and
           (
               (text[0] == '"' and text[-1] == '"') or
               (text[0] == "'" and text[-1] == "'")
           )
       ):
           text = text[1:-1]


       return text.strip()




   # Create variables
   greeting_text = clean_text(f"{greeting}, {user_name}")
   prompt_1_response = clean_text(prompt_1_response)
   prompt_2_response = clean_text(prompt_2_response)
   prompt_3_response = clean_text(prompt_3_response)




   return greeting_text, prompt_1_response, prompt_2_response, prompt_3_response




def clean_text(text):
    text = str(text)
    text = text.replace("\\n", "\n")

    if (
        len(text) >= 2 and
        (
            (text[0] == '"' and text[-1] == '"') or
            (text[0] == "'" and text[-1] == "'")
        )
    ):
        text = text[1:-1]

    return text.strip()


def generate_daily_ai_report(user_name="User"):

    make_current_csv()

    with open("greetings.txt", "r", encoding="utf-8") as gf:
        greetings = [
            line.strip()
            for line in gf.readlines()
            if line.strip()
        ]

    greeting = random.choice(greetings)

    ai_response = stan_prompt(
        "Give a detailed daily stock market briefing including:"
        " strongest buys,"
        " strongest sells,"
        " stocks worth watching,"
        " and major market trends."
    )

    final_text = f"""
{greeting}, {user_name}

{clean_text(ai_response)}
"""

    # Save report
    with open("daily_ai_report.txt", "w", encoding="utf-8") as file:
        file.write(final_text)

    # Save update date
    with open("last_ai_update.txt", "w") as file:
        file.write(str(datetime.now().date()))

    return final_text





def get_ai_report(user_name="User"):

    today = str(datetime.now().date())

    try:
        with open("last_ai_update.txt", "r") as file:
            saved_date = file.read().strip()

    except FileNotFoundError:
        saved_date = ""

    # Generate new report if outdated
    if saved_date != today:
        return generate_daily_ai_report(user_name)

    # Otherwise read existing report
    try:
        with open("daily_ai_report.txt", "r", encoding="utf-8") as file:
            return file.read()

    except FileNotFoundError:
        return generate_daily_ai_report(user_name)

if __name__ == '__main__':
   print(generate_ai_page_prompts())