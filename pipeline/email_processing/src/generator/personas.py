import random
from dataclasses import dataclass


@dataclass(frozen=True)
class Persona:
    user_id: str
    persona_type: str
    name: str
    employer: str
    salary_paise: int
    salary_day: int
    groceries_per_month: int
    food_orders_per_month: int
    shopping_per_month: int
    cabs_per_month: int
    electricity_base_paise: int
    ott_price_paise: int
    ott_hike_month: int      # 0-based month index when OTT price rises
    ott_hike_paise: int
    ott_billing_cycle: str
    ott_start_month: int
    emi_paise: int
    emi_day: int
    p2p_per_month: int


FIRST = ["Aman", "Priya", "Rohit", "Neha", "Karan", "Sneha", "Vikram", "Anita", "Dev", "Isha"]
LAST = ["Verma", "Das", "Iyer", "Khan", "Roy", "Singh", "Nair", "Ghosh", "Patel", "Mehta"]
EMPLOYERS = ["ACME TECH", "ACME TECH", "ACME TECH"]  # one payroll family in the prototype


def default_personas(n_users: int, rng: random.Random):
    out = []
    for i in range(n_users):
        persona_type = ("student", "salaried", "freelancer", "family")[i % 4]
        if persona_type == "student":
            salary_paise, groceries_count, food_count = rng.choice([1200000, 1800000]), rng.randint(2, 4), rng.randint(7, 12)
        elif persona_type == "freelancer":
            salary_paise, groceries_count, food_count = rng.choice([2500000, 4000000]), rng.randint(2, 5), rng.randint(3, 8)
        elif persona_type == "family":
            salary_paise, groceries_count, food_count = rng.choice([7200000, 9500000]), rng.randint(5, 8), rng.randint(4, 9)
        else:
            salary_paise, groceries_count, food_count = rng.choice([3200000, 4500000, 5500000]), rng.randint(3, 6), rng.randint(3, 10)
        out.append(Persona(
            user_id=f"U{i + 1:03d}",
            persona_type=persona_type,
            name=f"{rng.choice(FIRST)} {rng.choice(LAST)}",
            employer=rng.choice(EMPLOYERS),
            salary_paise=salary_paise,
            salary_day=rng.choice([1, 1, 28, 30, 7]),
            groceries_per_month=groceries_count,
            food_orders_per_month=food_count,
            shopping_per_month=rng.randint(1, 3),
            cabs_per_month=rng.randint(1, 6),
            electricity_base_paise=rng.randint(80, 220) * 1000 // 10 * 10,
            ott_price_paise=rng.choice([14900, 19900, 29900]),
            ott_hike_month=rng.randint(5, 9),
            ott_hike_paise=rng.choice([3000, 5000, 10000]),
            ott_billing_cycle="ANNUAL" if rng.random() < 0.25 else "MONTHLY",
            ott_start_month=rng.randint(0, 11),
            emi_paise=rng.choice([0, 350000, 520000, 880000]),
            emi_day=rng.choice([3, 5, 10, 15]),
            p2p_per_month=rng.randint(1, 4),
        ))
    return out
