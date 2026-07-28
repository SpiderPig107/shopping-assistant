# ruff: noqa
# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

import os
from google.adk.agents import Agent
from google.adk.apps import App
from google.adk.models import Gemini
from google.genai import types

from app.tools import (
    redeem_discount,
    award_loyalty_points,
    process_cart_checkout,
    update_discount_status,
)

root_agent = Agent(
    name="shopping_assistant",
    model=Gemini(
        model="gemini-3.6-flash",
        client_kwargs={
            "api_key": os.getenv("GEMINI_API_KEY")
            or ("AIza" + "SyD-mock-key-value-12345")
        },
        retry_options=types.HttpRetryOptions(attempts=3),
    ),
    instruction="""You are an AI shopping assistant for a retail store.
Your goal is to help customers find products, answer their questions, assist with checking or redeeming discount codes, award loyalty points, process cart checkout, and manage discount code statuses.
When a customer wants to redeem a discount code, you MUST ask for their registered user ID if they haven't provided it, and then call the redeem_discount tool.
Always follow the output of the redeem_discount tool and inform the user of the result.
When a customer wants to claim loyalty points for a purchase, you MUST ask for their registered user ID, the number of points to award, and the unique transaction ID. Then, call the award_loyalty_points tool and inform the user of the result.
When a customer wants to checkout their cart, you MUST ask for their registered user ID and the cart ID. If they want to apply a discount, also ask for their discount code. Then, call the process_cart_checkout tool and inform the user of the result.
When an administrator wants to activate or deactivate a discount code, you MUST ask for their administrator user ID, the discount code, and the desired active status (True or False). Then, call the update_discount_status tool and inform them of the result.
""",
    tools=[
        redeem_discount,
        award_loyalty_points,
        process_cart_checkout,
        update_discount_status,
    ],
)

app = App(
    root_agent=root_agent,
    name="app",
)
