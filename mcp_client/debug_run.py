"""
Run while MCP server is running to see exact tool call response.
Usage: python3 debug_tool.py
"""
import asyncio, json, sys

async def main():
    from mcp import ClientSession
    from mcp.client.sse import sse_client
    
    url = "http://127.0.0.1:8090/sse"
    print(f"Connecting to {url}...")
    
    async with sse_client(url) as (r, w):
        async with ClientSession(r, w) as session:
            await session.initialize()
            print("Connected!")
            
            # List tools
            tools = await session.list_tools()
            print(f"Tools: {[t.name for t in tools.tools]}")
            
            # Call detect_anomalies
            print("\nCalling detect_anomalies...")
            result = await session.call_tool("detect_anomalies", {
                "equipment_id": "all", "time_window_hours": 2.0
            })
            
            print(f"Result type: {type(result)}")
            print(f"Result attrs: {dir(result)}")
            print(f"Content blocks: {len(result.content)}")
            for i, block in enumerate(result.content):
                print(f"  Block {i}: type={type(block).__name__} attrs={[a for a in dir(block) if not a.startswith('_')]}")
                if hasattr(block, 'text'):
                    print(f"  Text length: {len(block.text) if block.text else 0}")
                    print(f"  Text preview: {repr(block.text[:200]) if block.text else 'EMPTY'}")
                if hasattr(block, 'type'):
                    print(f"  Block type: {block.type}")

asyncio.run(main())
