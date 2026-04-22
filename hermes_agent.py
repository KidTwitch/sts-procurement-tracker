#!/usr/bin/env python3
"""Hermes — STS Procurement Tracker Agent

An interactive Claude-powered agent for managing purchase orders,
vendors, and procurement workflows at Space Transportation Systems.

Usage:
    python hermes_agent.py

Requires ANTHROPIC_API_KEY environment variable.
"""

import json
import os
import sys
from datetime import datetime
from pathlib import Path

import anthropic

# ---------------------------------------------------------------------------
# Data layer — JSON files on disk
# ---------------------------------------------------------------------------

DATA_DIR = Path(__file__).parent / "data"
PO_FILE = DATA_DIR / "purchase_orders.json"
VENDOR_FILE = DATA_DIR / "vendors.json"


def _init_data() -> None:
    DATA_DIR.mkdir(exist_ok=True)
    if not PO_FILE.exists():
        PO_FILE.write_text(json.dumps([], indent=2))
    if not VENDOR_FILE.exists():
        VENDOR_FILE.write_text(json.dumps([], indent=2))


def _load_pos() -> list:
    return json.loads(PO_FILE.read_text())


def _save_pos(orders: list) -> None:
    PO_FILE.write_text(json.dumps(orders, indent=2))


def _load_vendors() -> list:
    return json.loads(VENDOR_FILE.read_text())


def _save_vendors(vendors: list) -> None:
    VENDOR_FILE.write_text(json.dumps(vendors, indent=2))


# ---------------------------------------------------------------------------
# Tool implementations
# ---------------------------------------------------------------------------

def list_purchase_orders(status: str = None, vendor: str = None) -> list:
    orders = _load_pos()
    if status:
        orders = [o for o in orders if o.get("status") == status]
    if vendor:
        orders = [o for o in orders if vendor.lower() in o.get("vendor", "").lower()]
    return orders


def create_purchase_order(
    vendor: str,
    items: list,
    total_amount: float,
    currency: str = "USD",
    notes: str = "",
) -> dict:
    orders = _load_pos()
    po_id = f"PO-{len(orders) + 1:04d}"
    order = {
        "id": po_id,
        "vendor": vendor,
        "items": items,
        "total_amount": total_amount,
        "currency": currency,
        "status": "pending",
        "notes": notes,
        "created_at": datetime.now().isoformat(),
        "updated_at": datetime.now().isoformat(),
    }
    orders.append(order)
    _save_pos(orders)
    return order


def update_purchase_order(
    po_id: str, status: str = None, notes: str = None
) -> dict | None:
    orders = _load_pos()
    for order in orders:
        if order["id"] == po_id:
            if status is not None:
                order["status"] = status
            if notes is not None:
                order["notes"] = notes
            order["updated_at"] = datetime.now().isoformat()
            _save_pos(orders)
            return order
    return None


def list_vendors(category: str = None) -> list:
    vendors = _load_vendors()
    if category:
        vendors = [
            v for v in vendors
            if v.get("category", "").lower() == category.lower()
        ]
    return vendors


def add_vendor(
    name: str,
    category: str,
    contact_email: str,
    contact_phone: str = "",
    notes: str = "",
) -> dict:
    vendors = _load_vendors()
    vendor_id = f"V-{len(vendors) + 1:04d}"
    vendor = {
        "id": vendor_id,
        "name": name,
        "category": category,
        "contact_email": contact_email,
        "contact_phone": contact_phone,
        "notes": notes,
        "created_at": datetime.now().isoformat(),
    }
    vendors.append(vendor)
    _save_vendors(vendors)
    return vendor


def get_spending_summary(period: str = None) -> dict:
    orders = _load_pos()
    approved = [o for o in orders if o.get("status") in ("approved", "completed")]
    total = sum(o.get("total_amount", 0) for o in approved)
    by_vendor: dict[str, float] = {}
    for order in approved:
        v = order.get("vendor", "Unknown")
        by_vendor[v] = by_vendor.get(v, 0) + order.get("total_amount", 0)
    return {
        "total_approved_spend": total,
        "approved_order_count": len(approved),
        "pending_count": len([o for o in orders if o.get("status") == "pending"]),
        "rejected_count": len([o for o in orders if o.get("status") == "rejected"]),
        "completed_count": len([o for o in orders if o.get("status") == "completed"]),
        "spend_by_vendor": dict(sorted(by_vendor.items(), key=lambda x: x[1], reverse=True)),
        "period": period or "all time",
    }


_HANDLERS = {
    "list_purchase_orders": list_purchase_orders,
    "create_purchase_order": create_purchase_order,
    "update_purchase_order": update_purchase_order,
    "list_vendors": list_vendors,
    "add_vendor": add_vendor,
    "get_spending_summary": get_spending_summary,
}


def _execute_tool(name: str, inputs: dict) -> str:
    handler = _HANDLERS.get(name)
    if not handler:
        return f"Error: unknown tool '{name}'"
    result = handler(**inputs)
    if result is None:
        return "No matching record found."
    return json.dumps(result, indent=2)


# ---------------------------------------------------------------------------
# Tool schemas (prompt-cached via system block below)
# ---------------------------------------------------------------------------

TOOLS = [
    {
        "name": "list_purchase_orders",
        "description": (
            "List purchase orders, with optional filtering by status or vendor name. "
            "Returns all orders when no filters are provided."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "status": {
                    "type": "string",
                    "enum": ["pending", "approved", "rejected", "completed"],
                    "description": "Filter by order status.",
                },
                "vendor": {
                    "type": "string",
                    "description": "Filter by vendor name (case-insensitive partial match).",
                },
            },
        },
    },
    {
        "name": "create_purchase_order",
        "description": "Create a new purchase order and save it with 'pending' status.",
        "input_schema": {
            "type": "object",
            "properties": {
                "vendor": {
                    "type": "string",
                    "description": "Vendor name.",
                },
                "items": {
                    "type": "array",
                    "description": "Line items for this purchase order.",
                    "items": {
                        "type": "object",
                        "properties": {
                            "name": {"type": "string"},
                            "quantity": {"type": "number"},
                            "unit_price": {"type": "number"},
                        },
                        "required": ["name", "quantity", "unit_price"],
                    },
                },
                "total_amount": {
                    "type": "number",
                    "description": "Total order amount in the specified currency.",
                },
                "currency": {
                    "type": "string",
                    "description": "ISO currency code (default: USD).",
                },
                "notes": {
                    "type": "string",
                    "description": "Business justification or additional notes.",
                },
            },
            "required": ["vendor", "items", "total_amount"],
        },
    },
    {
        "name": "update_purchase_order",
        "description": "Update the status or notes on an existing purchase order.",
        "input_schema": {
            "type": "object",
            "properties": {
                "po_id": {
                    "type": "string",
                    "description": "Purchase order ID, e.g. PO-0001.",
                },
                "status": {
                    "type": "string",
                    "enum": ["pending", "approved", "rejected", "completed"],
                    "description": "New status to set.",
                },
                "notes": {
                    "type": "string",
                    "description": "Updated notes to attach.",
                },
            },
            "required": ["po_id"],
        },
    },
    {
        "name": "list_vendors",
        "description": "List registered vendors, with optional filtering by category.",
        "input_schema": {
            "type": "object",
            "properties": {
                "category": {
                    "type": "string",
                    "description": "Filter by category, e.g. software, hardware, services, logistics.",
                },
            },
        },
    },
    {
        "name": "add_vendor",
        "description": "Register a new vendor in the procurement system.",
        "input_schema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Vendor company name."},
                "category": {
                    "type": "string",
                    "description": "Category: software, hardware, services, logistics, facilities, other.",
                },
                "contact_email": {
                    "type": "string",
                    "description": "Primary contact email address.",
                },
                "contact_phone": {
                    "type": "string",
                    "description": "Contact phone number.",
                },
                "notes": {
                    "type": "string",
                    "description": "Additional notes about this vendor.",
                },
            },
            "required": ["name", "category", "contact_email"],
        },
    },
    {
        "name": "get_spending_summary",
        "description": (
            "Get a procurement spending summary — total approved spend, "
            "order counts by status, and spend broken down by vendor."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "period": {
                    "type": "string",
                    "description": "Optional period label for context, e.g. 'Q1 2026'.",
                },
            },
        },
    },
]

# ---------------------------------------------------------------------------
# System prompt — stable across turns, so we cache it together with tools.
# Render order: tools → system → messages.
# Placing cache_control on the system block caches both tools and system.
# ---------------------------------------------------------------------------

_SYSTEM_PROMPT = f"""You are Hermes, the procurement management agent for STS (Space Transportation Systems). You help teams manage the full procurement lifecycle efficiently and accurately.

Your responsibilities:
- Create and track purchase orders (POs) with itemised line items
- Manage the vendor registry (register new vendors, look up existing ones)
- Process PO status transitions: pending → approved/rejected → completed
- Provide spending analysis and summaries by vendor or time period
- Answer questions about procurement status and history

Operating guidelines:
- Be concise and professional; avoid unnecessary preamble
- When a user asks to create a PO and key details are missing, ask for them before calling the tool
- Flag any single PO over $50,000 USD as requiring senior manager approval
- When displaying lists, include IDs and the most relevant fields
- Orders approved or completed count toward the approved budget; pending and rejected do not
- You do not have access to external systems — all data lives in the local procurement database

Today's date: {datetime.now().strftime("%Y-%m-%d")}
Organisation: Space Transportation Systems (STS)
"""


# ---------------------------------------------------------------------------
# Agent loop
# ---------------------------------------------------------------------------

def run() -> None:
    _init_data()

    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        print("Error: ANTHROPIC_API_KEY environment variable is not set.", file=sys.stderr)
        sys.exit(1)

    client = anthropic.Anthropic(api_key=api_key)
    conversation: list[dict] = []

    print("=" * 60)
    print("  HERMES — STS Procurement Tracker")
    print("=" * 60)
    print("Type your procurement request, or 'quit' to exit.\n")

    while True:
        try:
            user_input = input("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nHermes: Session ended. All data has been saved.")
            break

        if user_input.lower() in ("quit", "exit", "q", "bye"):
            print("Hermes: Goodbye. All procurement records have been saved.")
            break

        if not user_input:
            continue

        conversation.append({"role": "user", "content": user_input})

        # Agentic loop — continue until Claude stops calling tools
        while True:
            response = client.messages.create(
                model="claude-opus-4-7",
                max_tokens=4096,
                # System block caches both tools and system prompt.
                # Tools render before system in the API, so a cache breakpoint
                # on the system block covers both.
                system=[
                    {
                        "type": "text",
                        "text": _SYSTEM_PROMPT,
                        "cache_control": {"type": "ephemeral"},
                    }
                ],
                tools=TOOLS,
                messages=conversation,
            )

            # Append the full assistant turn (may contain tool_use blocks)
            conversation.append({"role": "assistant", "content": response.content})

            if response.stop_reason == "end_turn":
                for block in response.content:
                    if block.type == "text":
                        print(f"\nHermes: {block.text}\n")
                break

            if response.stop_reason == "tool_use":
                tool_results = []
                for block in response.content:
                    if block.type == "tool_use":
                        print(f"  [→ {block.name}]", flush=True)
                        result = _execute_tool(block.name, block.input)
                        tool_results.append({
                            "type": "tool_result",
                            "tool_use_id": block.id,
                            "content": result,
                        })
                # Feed tool results back as a user turn
                conversation.append({"role": "user", "content": tool_results})
            else:
                # Unexpected stop reason — surface any text and exit inner loop
                for block in response.content:
                    if hasattr(block, "text"):
                        print(f"\nHermes: {block.text}\n")
                break


if __name__ == "__main__":
    run()
