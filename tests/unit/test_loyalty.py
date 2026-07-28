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

import pytest
from app.tools import (
    award_loyalty_points,
    process_cart_checkout,
    update_discount_status,
    USER_POINTS,
    PROCESSED_TRANSACTIONS,
    CARTS,
    REDEEMED_CODES,
    VALID_CODES,
)


@pytest.fixture(autouse=True)
def reset_stores():
    """Reset the in-memory stores before each test."""
    USER_POINTS.clear()
    PROCESSED_TRANSACTIONS.clear()
    REDEEMED_CODES.clear()
    CARTS.clear()
    CARTS.update({
        "cart_123": {"user_id": "user_A", "total": 100.0, "status": "active"},
        "cart_456": {"user_id": "user_B", "total": 250.0, "status": "active"},
    })
    VALID_CODES.clear()
    VALID_CODES.update({"WELCOME50", "SUMMER20"})


def test_award_loyalty_points_success():
    """Verify happy path for awarding points."""
    result = award_loyalty_points(
        user_id="user_123", points=500, transaction_id="TXN_001"
    )
    assert result["status"] == "success"
    assert "Successfully awarded 500 points" in result["message"]
    assert USER_POINTS["user_123"] == 500
    assert "TXN_001" in PROCESSED_TRANSACTIONS


def test_award_loyalty_points_idempotency():
    """Verify that duplicate transactions are rejected."""
    result1 = award_loyalty_points(
        user_id="user_123", points=500, transaction_id="TXN_001"
    )
    assert result1["status"] == "success"

    result2 = award_loyalty_points(
        user_id="user_123", points=200, transaction_id="TXN_001"
    )
    assert result2["status"] == "error"
    assert "already been processed" in result2["message"]
    assert USER_POINTS["user_123"] == 500


def test_award_loyalty_points_negative_or_zero():
    """Verify that negative or zero points are rejected."""
    # Zero points
    result = award_loyalty_points(
        user_id="user_123", points=0, transaction_id="TXN_001"
    )
    assert result["status"] == "error"
    assert "Validation failed" in result["message"]

    # Negative points
    result2 = award_loyalty_points(
        user_id="user_123", points=-10, transaction_id="TXN_002"
    )
    assert result2["status"] == "error"
    assert "Validation failed" in result2["message"]


def test_award_loyalty_points_excessive():
    """Verify that points exceeding the 10000 limit are rejected."""
    result = award_loyalty_points(
        user_id="user_123", points=10001, transaction_id="TXN_001"
    )
    assert result["status"] == "error"
    assert "Validation failed" in result["message"]


def test_award_loyalty_points_invalid_inputs():
    """Verify that empty strings or invalid types are rejected."""
    # Empty user ID
    result1 = award_loyalty_points(user_id="", points=100, transaction_id="TXN_001")
    assert result1["status"] == "error"
    assert "Validation failed" in result1["message"]

    # Empty transaction ID
    result2 = award_loyalty_points(
        user_id="user_123", points=100, transaction_id=""
    )
    assert result2["status"] == "error"
    assert "Validation failed" in result2["message"]


def test_process_cart_checkout_success_no_discount():
    """Verify happy path checkout without any discount."""
    result = process_cart_checkout(cart_id="cart_123", user_id="user_A")
    assert result["status"] == "success"
    assert result["total"] == 100.0
    assert CARTS["cart_123"]["status"] == "completed"


def test_process_cart_checkout_success_with_discount_50():
    """Verify discount application of 50% for WELCOME50."""
    result = process_cart_checkout(
        cart_id="cart_123", user_id="user_A", discount_code="WELCOME50"
    )
    assert result["status"] == "success"
    assert result["total"] == 50.0  # 100 * 0.5
    assert CARTS["cart_123"]["status"] == "completed"
    assert REDEEMED_CODES["WELCOME50"] == "user_A"


def test_process_cart_checkout_success_with_discount_20():
    """Verify discount application of 20% for SUMMER20."""
    result = process_cart_checkout(
        cart_id="cart_456", user_id="user_B", discount_code="SUMMER20"
    )
    assert result["status"] == "success"
    assert result["total"] == 200.0  # 250 * 0.8
    assert CARTS["cart_456"]["status"] == "completed"
    assert REDEEMED_CODES["SUMMER20"] == "user_B"


def test_process_cart_checkout_wrong_owner():
    """Verify checkout is rejected if cart does not belong to user."""
    result = process_cart_checkout(cart_id="cart_123", user_id="user_B")
    assert result["status"] == "error"
    assert "does not belong to user" in result["message"]
    assert CARTS["cart_123"]["status"] == "active"


def test_process_cart_checkout_not_found():
    """Verify checkout is rejected if cart is not found."""
    result = process_cart_checkout(cart_id="cart_999", user_id="user_A")
    assert result["status"] == "error"
    assert "not found" in result["message"]


def test_process_cart_checkout_double_checkout():
    """Verify a cart cannot be checked out twice."""
    result1 = process_cart_checkout(cart_id="cart_123", user_id="user_A")
    assert result1["status"] == "success"

    result2 = process_cart_checkout(cart_id="cart_123", user_id="user_A")
    assert result2["status"] == "error"
    assert "already been checked out" in result2["message"]


def test_process_cart_checkout_invalid_discount():
    """Verify checkout is rejected if discount code is invalid or already redeemed."""
    # Invalid discount code
    result1 = process_cart_checkout(
        cart_id="cart_123", user_id="user_A", discount_code="INVALID100"
    )
    assert result1["status"] == "error"
    assert "Failed to apply discount" in result1["message"]
    assert CARTS["cart_123"]["status"] == "active"

    # Already redeemed discount code
    # Redeem first
    REDEEMED_CODES["WELCOME50"] = "user_B"
    result2 = process_cart_checkout(
        cart_id="cart_123", user_id="user_A", discount_code="WELCOME50"
    )
    assert result2["status"] == "error"
    assert "already been redeemed" in result2["message"]
    assert CARTS["cart_123"]["status"] == "active"


def test_process_cart_checkout_invalid_inputs():
    """Verify input validation rules in Pydantic schema."""
    # Empty cart_id
    result1 = process_cart_checkout(cart_id="", user_id="user_A")
    assert result1["status"] == "error"
    assert "Validation failed" in result1["message"]

    # Empty user_id
    result2 = process_cart_checkout(cart_id="cart_123", user_id="")
    assert result2["status"] == "error"
    assert "Validation failed" in result2["message"]


def test_update_discount_status_activate_success():
    """Verify authorized admin can successfully activate a new code."""
    assert "PROMO15" not in VALID_CODES
    result = update_discount_status(code="PROMO15", active=True, user_id="admin_1")
    assert result["status"] == "success"
    assert "successfully activated" in result["message"]
    assert "PROMO15" in VALID_CODES


def test_update_discount_status_deactivate_success():
    """Verify authorized admin can successfully deactivate an existing code."""
    assert "WELCOME50" in VALID_CODES
    result = update_discount_status(code="WELCOME50", active=False, user_id="admin_2")
    assert result["status"] == "success"
    assert "successfully deactivated" in result["message"]
    assert "WELCOME50" not in VALID_CODES


def test_update_discount_status_unauthorized():
    """Verify non-admin user is rejected from updating discount status."""
    result = update_discount_status(code="WELCOME50", active=False, user_id="user_A")
    assert result["status"] == "error"
    assert "not authorized" in result["message"]
    assert "WELCOME50" in VALID_CODES


def test_update_discount_status_invalid_inputs():
    """Verify Pydantic validation for update_discount_status parameters."""
    # Empty code
    result1 = update_discount_status(code="", active=True, user_id="admin_1")
    assert result1["status"] == "error"
    assert "Validation failed" in result1["message"]

    # Empty user_id
    result2 = update_discount_status(code="PROMO10", active=True, user_id="")
    assert result2["status"] == "error"
    assert "Validation failed" in result2["message"]


def test_update_discount_status_integration():
    """Verify integration of deactivated code with redeem_discount and process_cart_checkout."""
    # Deactivate WELCOME50
    result_deact = update_discount_status(
        code="WELCOME50", active=False, user_id="admin_1"
    )
    assert result_deact["status"] == "success"

    # Verify redeem_discount fails now
    from app.tools import redeem_discount

    result_redeem = redeem_discount(code="WELCOME50", user_id="user_A")
    assert result_redeem["status"] == "error"
    assert "Invalid discount code" in result_redeem["message"]

    # Verify process_cart_checkout fails to apply it
    result_checkout = process_cart_checkout(
        cart_id="cart_123", user_id="user_A", discount_code="WELCOME50"
    )
    assert result_checkout["status"] == "error"
    assert "Failed to apply discount" in result_checkout["message"]
