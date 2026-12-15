"""MCP server: exposes the read-only bank tools to any MCP client
(Claude Desktop, Claude Code, or your own agent).

    python mcp_server.py               # stdio, dev split
    KYC_SPLIT=test python mcp_server.py

There is no write tool on purpose. The model can investigate and recommend;
only a human can act on an account.
"""
import os

try:                                    # mcp 2.x
    from mcp.server.mcpserver import MCPServer as _Server
except ImportError:                     # mcp 1.x
    from mcp.server.fastmcp import FastMCP as _Server

from kyc.tools import Bank

bank = Bank(os.environ.get("KYC_SPLIT", "dev"))
server = _Server("kyc-review",
                 instructions="Read-only tools for reviewing a bank customer for "
                              "financial-crime red flags. Synthetic data only.")


@server.tool()
def get_customer_profile(customer_id: str) -> dict:
    """KYC profile: name, date of birth, occupation, declared income, notes on file."""
    return bank.get_customer_profile(customer_id)


@server.tool()
def account_summary(customer_id: str) -> dict:
    """Totals for the last 90 days: credits, debits, channels, counterparty countries."""
    return bank.account_summary(customer_id)


@server.tool()
def list_transactions(customer_id: str, min_amount_inr: int = 0, channel: str = "") -> dict:
    """Transactions for the customer, optionally filtered by minimum amount and channel."""
    return bank.list_transactions(customer_id, min_amount_inr, channel)


@server.tool()
def screen_name(name: str) -> dict:
    """Screen a name against the watchlist. Compare date of birth before treating a hit as a match."""
    return bank.screen_name(name)


@server.tool()
def get_policy() -> dict:
    """The bank's red-flag policy and thresholds."""
    return bank.get_policy()


if __name__ == "__main__":
    server.run()
