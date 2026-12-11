# Pip in ChatGPT and Claude

[PR 547](https://github.com/for-real-labs/brickbuilder-ai/pull/547) · December 11, 2026 · Pip agent (`pip-agent`)

Both chat connectors now call the website’s hosted Pip generation and edit path. The previous connector used the Basic brick generator. Hosted builds use the All parts billing policy of 20 credits. The server returns the exact model, instructions and eligible parts checkout links. The website and connectors share the same Pip prompt and checks.

The MCP tests cover request routing, identity, cost disclosure and result links. They mock generation and do not measure live AI spend or build quality. See backend/src/mcp_server.py.
