"""Journeys: what each persona is trying to do, the data they will type,
and how the agent knows they succeeded."""

JOURNEYS = [
    {
        "id": "signup",
        "name": "Create an account",
        "goal": "Sign up for a new account on the shop.",
        "entry": ["sign up", "register", "create account"],
        "cta": ["create account", "sign up", "register", "proceed", "continue", "submit"],
        "success_url": ["/welcome"],
        "success_text": ["account created", "account has been created"],
        "reasonable_pages": 3,
    },
    {
        "id": "checkout",
        "name": "Buy a product",
        "goal": "Buy a pair of white sneakers and reach the order confirmation.",
        "entry": ["sneakers", "view details", "buy now"],
        "cta": ["place order", "yes, place", "yes", "pay", "confirm", "add to bag", "add to cart", "checkout", "continue", "next", "proceed"],
        "success_url": ["/order/confirmed"],
        "success_text": ["order confirmed", "order is on its way"],
        "reasonable_pages": 6,
    },
    {
        "id": "contact",
        "name": "Send a support message",
        "goal": "Ask the shop about an order that has not arrived yet.",
        "entry": ["contact us", "contact", "support"],
        "cta": ["send message", "send", "submit", "fire away"],
        "success_url": ["/contact/sent"],
        "success_text": ["message sent", "we'll reply"],
        "reasonable_pages": 3,
    },
]

BY_ID = {j["id"]: j for j in JOURNEYS}

# Words that should never be clicked while pursuing a goal
AVOID = ["back", "cancel", "remove", "sign out", "log out", "delete", "continue shopping", "browse the shop",
         "start shopping", "help"]


def persona_data(persona):
    """Values the persona types into forms. Lists are candidates tried in order."""
    name = {"first_time": "Meera Iyer", "elderly": "Raghavan Pillai", "low_vision": "Anita Desai",
            "non_native": "Kenji Watanabe", "power_user": "Dev Malhotra"}.get(persona["id"], "Test User")
    return {
        "name": [name],
        "email": [f"{persona['id']}@example.com"],
        "password": ["kettle2026", "Kettle@2026"],
        "confirm": ["kettle2026", "Kettle@2026"],
        "phone": ["9876543210"],
        "pin": ["560001"],
        "address": ["14 MG Road, Bengaluru"],
        "city": ["Bengaluru"],
        "card": ["4111 1111 1111 1111"],
        "expiry": ["12/28", "12/2028", "122028"],
        "cvv": ["123"],
        "message": ["My order from last week has not arrived yet. Could you check where it is?"],
        "subject": ["Order not arrived"],
        "topic": ["order", "something else", "other"],
    }
