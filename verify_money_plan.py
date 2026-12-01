import sys
sys.path.insert(0, r'e:\Mark-XXXIX-main\Mark-XXXIX-main')
from actions.money_maker import build_online_income_plan

plan = build_online_income_plan(
    goal='make $500/month',
    skills='writing, coding',
    budget='$100',
    timeframe='30 days',
    available_hours='10 hours/week',
)
print(plan)
