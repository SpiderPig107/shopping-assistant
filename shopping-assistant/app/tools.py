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

import threading
from typing import Optional
from pydantic import BaseModel, Field

# Thread-safe in-memory store
VALID_CODES = {"WELCOME50", "SUMMER20"}
ADMIN_USERS = {"admin_1", "admin_2"}
REDEEMED_CODES = {}  # maps code -> user_id
USER_POINTS = {}  # maps user_id -> points
PROCESSED_TRANSACTIONS = set()  # set of transaction_ids
CARTS = {
    "cart_123": {"user_id": "user_A", "total": 100.0, "status": "active"},
    "cart_456": {"user_id": "user_B", "total": 250.0, "status": "active"},
}
_lock = threading.RLock()


class UpdateDiscountStatusInput(BaseModel):
    """Validation schema for updating discount code status."""

    code: str = Field(..., min_length=1, description="The discount code to update.")
    active: bool = Field(..., description="True to activate, False to deactivate.")
    user_id: str = Field(..., min_length=1, description="The administrator user ID making the request.")


class ProcessCartCheckoutInput(BaseModel):
    """Validation schema for processing cart checkout."""

    cart_id: str = Field(..., min_length=1, description="The unique cart ID to checkout.")
    discount_code: Optional[str] = Field(None, description="Optional discount code to apply.")
    user_id: str = Field(..., min_length=1, description="The registered user ID performing the checkout.")


class AwardLoyaltyPointsInput(BaseModel):
    """Validation schema for awarding loyalty points."""

    user_id: str = Field(..., min_length=1, description="The registered user ID.")
    points: int = Field(
        ..., gt=0, le=10000, description="The number of loyalty points to award."
    )
    transaction_id: str = Field(
        ..., min_length=1, description="A unique transaction ID for the purchase."
    )


def redeem_discount(code: str, user_id: str) -> dict:
    """Redeem a single-use discount code.

    Args:
        code: The discount code to redeem (e.g., WELCOME50, SUMMER20).
        user_id: The registered user ID redeeming the discount.

    Returns:
        A dict containing the status of the redemption.
    """
    if not user_id or not user_id.strip():
        return {"status": "error", "message": "A registered user ID is required."}

    normalized_code = code.strip().upper()
    if normalized_code not in VALID_CODES:
        return {"status": "error", "message": f"Invalid discount code: {code}"}

    with _lock:
        if normalized_code in REDEEMED_CODES:
            redeemed_by = REDEEMED_CODES[normalized_code]
            return {
                "status": "error",
                "message": f"Discount code {code} has already been redeemed by user {redeemed_by}.",
            }

        REDEEMED_CODES[normalized_code] = user_id

    return {
        "status": "success",
        "message": f"Discount code {code} successfully redeemed for user {user_id}!",
    }


def award_loyalty_points(user_id: str, points: int, transaction_id: str) -> dict:
    """Award loyalty points to a user's account after a successful purchase.

    Args:
        user_id: The registered user ID receiving the points.
        points: The number of points to award (must be positive).
        transaction_id: The unique purchase transaction ID to prevent double-claiming.

    Returns:
        A dict containing the status of the points award.
    """
    try:
        # Validate inputs using Pydantic model
        AwardLoyaltyPointsInput(
            user_id=user_id, points=points, transaction_id=transaction_id
        )
    except Exception as e:
        return {"status": "error", "message": f"Validation failed: {str(e)}"}

    stripped_user = user_id.strip()
    stripped_txn = transaction_id.strip()

    with _lock:
        if stripped_txn in PROCESSED_TRANSACTIONS:
            return {
                "status": "error",
                "message": f"Transaction {transaction_id} has already been processed.",
            }

        PROCESSED_TRANSACTIONS.add(stripped_txn)
        USER_POINTS[stripped_user] = USER_POINTS.get(stripped_user, 0) + points

    return {
        "status": "success",
        "message": f"Successfully awarded {points} points to user {user_id}. New balance: {USER_POINTS[stripped_user]}.",
    }


def process_cart_checkout(
    cart_id: str, user_id: str, discount_code: Optional[str] = None
) -> dict:
    """Process checkout for a cart, applying an optional discount code.

    Args:
        cart_id: The unique cart ID to checkout.
        user_id: The registered user ID performing the checkout.
        discount_code: Optional discount code to apply.

    Returns:
        A dict containing checkout status, final amount, and message.
    """
    try:
        # Validate inputs using Pydantic model
        ProcessCartCheckoutInput(
            cart_id=cart_id, user_id=user_id, discount_code=discount_code
        )
    except Exception as e:
        return {"status": "error", "message": f"Validation failed: {str(e)}"}

    stripped_cart = cart_id.strip()
    stripped_user = user_id.strip()

    with _lock:
        if stripped_cart not in CARTS:
            return {"status": "error", "message": f"Cart {cart_id} not found."}

        cart = CARTS[stripped_cart]

        if cart["user_id"] != stripped_user:
            return {
                "status": "error",
                "message": f"Cart {cart_id} does not belong to user {user_id}.",
            }

        if cart["status"] == "completed":
            return {
                "status": "error",
                "message": f"Cart {cart_id} has already been checked out.",
            }

        final_total = cart["total"]

        if discount_code:
            # Call redeem_discount to validate and consume the code
            discount_result = redeem_discount(code=discount_code, user_id=stripped_user)
            if discount_result["status"] == "error":
                return {
                    "status": "error",
                    "message": f"Failed to apply discount: {discount_result['message']}",
                }

            # Apply reduction (50% for WELCOME50, 20% for SUMMER20, default 10% otherwise)
            normalized_code = discount_code.strip().upper()
            if normalized_code.endswith("50"):
                reduction = 0.5
            elif normalized_code.endswith("20"):
                reduction = 0.2
            else:
                reduction = 0.1

            final_total = round(final_total * (1 - reduction), 2)

        cart["status"] = "completed"
        cart["total"] = final_total

    discount_applied_msg = (
        f" with discount {discount_code} applied" if discount_code else ""
    )
    return {
        "status": "success",
        "message": f"Checkout successful for cart {cart_id}{discount_applied_msg}. Total charged: ${final_total:.2f}.",
        "total": final_total,
    }


def update_discount_status(code: str, active: bool, user_id: str) -> dict:
    """Update the status of a discount code (activate/deactivate). Only administrators allowed.

    Args:
        code: The discount code to update.
        active: True to activate, False to deactivate.
        user_id: The administrator user ID making the request.

    Returns:
        A dict containing status and message.
    """
    try:
        # Validate inputs using Pydantic model
        UpdateDiscountStatusInput(code=code, active=active, user_id=user_id)
    except Exception as e:
        return {"status": "error", "message": f"Validation failed: {str(e)}"}

    stripped_user = user_id.strip()
    normalized_code = code.strip().upper()

    with _lock:
        if stripped_user not in ADMIN_USERS:
            return {
                "status": "error",
                "message": f"User {user_id} is not authorized to update discount code status.",
            }

        if active:
            VALID_CODES.add(normalized_code)
            action = "activated"
        else:
            VALID_CODES.discard(normalized_code)
            action = "deactivated"

    return {
        "status": "success",
        "message": f"Discount code {normalized_code} successfully {action}.",
    }
