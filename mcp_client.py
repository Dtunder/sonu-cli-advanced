import asyncio
import json
import logging
import sys
from typing import Dict, Any, List, Optional

logger = logging.getLogger("MCPClient")

class MCPClient:
    """Asynchroner Model Context Protocol (MCP) Client.
    
    Ermöglicht das Starten lokaler MCP-Server als Subprozess und die Kommunikation
    via standardisiertem JSON-RPC über stdin/stdout.
    """
    def __init__(self, server_command: str, server_args: Optional[List[str]] = None):
        self.server_command = server_command
        self.server_args = server_args or []
        self.process: Optional[asyncio.subprocess.Process] = None
        self.request_id = 0
        self.pending_requests: Dict[int, asyncio.Future] = {}
        self.reader_task: Optional[asyncio.Task] = None
        self.tools: List[Dict[str, Any]] = []

    async def start(self) -> bool:
        """Startet den MCP-Serverprozess."""
        try:
            logger.info(f"Starte MCP-Server: {self.server_command} {' '.join(self.server_args)}")
            self.process = await asyncio.create_subprocess_exec(
                self.server_command,
                *self.server_args,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL
            )
            self.reader_task = asyncio.create_task(self._read_loop())
            return True
        except Exception as e:
            logger.error(f"Fehler beim Starten des MCP-Servers: {e}")
            return False

    async def _read_loop(self):
        """Liest kontinuierlich JSON-RPC-Nachrichten vom Server-stdout."""
        while self.process and self.process.stdout:
            try:
                line = await self.process.stdout.readline()
                if not line:
                    break
                
                message = json.loads(line.decode("utf-8").strip())
                if "id" in message:
                    req_id = message["id"]
                    if req_id in self.pending_requests:
                        future = self.pending_requests.pop(req_id)
                        if "error" in message:
                            future.set_exception(Exception(message["error"].get("message", "Unbekannter Fehler")))
                        else:
                            future.set_result(message.get("result", {}))
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Fehler im MCP-Leseloop: {e}")
                await asyncio.sleep(0.1)

    async def _send_request(self, method: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Sendet einen JSON-RPC Request an den Server."""
        if not self.process or not self.process.stdin:
            raise Exception("MCP-Server ist nicht gestartet.")

        self.request_id += 1
        req_id = self.request_id
        future = asyncio.get_running_loop().create_future()
        self.pending_requests[req_id] = future

        request = {
            "jsonrpc": "2.0",
            "id": req_id,
            "method": method,
            "params": params or {}
        }
        
        payload = (json.dumps(request) + "\n").encode("utf-8")
        self.process.stdin.write(payload)
        await self.process.stdin.drain()
        
        return await future

    async def list_tools(self) -> List[Dict[str, Any]]:
        """Fragt die verfügbaren Tools vom Server ab."""
        try:
            result = await self._send_request("tools/list")
            self.tools = result.get("tools", [])
            return self.tools
        except Exception as e:
            logger.error(f"Fehler bei tools/list: {e}")
            return []

    async def call_tool(self, tool_name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        """Ruft ein Tool auf dem Server auf."""
        try:
            params = {
                "name": tool_name,
                "arguments": arguments
            }
            result = await self._send_request("tools/call", params)
            return result
        except Exception as e:
            logger.error(f"Fehler bei tools/call für {tool_name}: {e}")
            return {"isError": True, "content": [{"type": "text", "text": str(e)}]}

    async def stop(self):
        """Beendet den Serverprozess sauber."""
        if self.reader_task:
            self.reader_task.cancel()
        if self.process:
            try:
                self.process.terminate()
                await self.process.wait()
            except Exception:
                pass
        logger.info("MCP Client gestoppt.")
