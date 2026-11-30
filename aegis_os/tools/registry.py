from collections.abc import Iterator
from typing import Any

from aegis_os.tools.base import BaseAegisTool, ToolResult


class ToolRegistry:
    def __init__(self, tools: Any | None = None) -> None:
        self._tools: dict[str, BaseAegisTool] = {}
        if isinstance(tools, ToolRegistry):
            self._tools = dict(tools._tools)
        elif isinstance(tools, dict):
            for tool in tools.values():
                self.register(tool)
        elif tools:
            for tool in tools:
                self.register(tool)

    def register(self,tool: BaseAegisTool,overwrite: bool=False) -> None:
        if tool.name in self._tools and not overwrite:
            raise ValueError(
                f"Tool with name '{tool.name}' is already registered in ToolRegistry."
            )
        self._tools[tool.name]=tool

    def get(self, name: str) -> BaseAegisTool | None:
        return self._tools.get(name)

    def require(self,name: str) -> BaseAegisTool:
        if name not in self._tools:
            raise KeyError(
                f"Tool '{name}' is not registered. Available tools: {list(self._tools.keys())}"
            )
        return self._tools[name]

    def call(self, name: str, **kwargs: Any) -> ToolResult:
        return self.require(name).run(kwargs)

    def list_tools(self) -> list[BaseAegisTool]:
        return list(self._tools.values())

    def list_names(self) -> list[str]:
        return list(self._tools.keys())

    def all_tools(self) -> dict[str, BaseAegisTool]:
        return dict(self._tools)

    def to_json_schemas(self) -> list[dict[str, Any]]:
        schemas=[]
        for tool in self._tools.values():
            schema={
                "type":"function",
                "function":{
                    "name":tool.name,
                    "description": tool.description,
                    "parameters": tool.args_schema.model_json_schema(),
                },
            }
            schemas.append(schema)
        return schemas

    def format_tool_descriptions(self) -> str:
        if not self._tools:
            return "No tools available."

        lines = ["### Available Tools:"]
        for tool in self._tools.values():
            param_schema=tool.args_schema.model_json_schema()
            properties=param_schema.get("properties",{})
            required=param_schema.get("required",[])

            param_lines=[]
            for prop_name,prop_data in properties.items():
                req_marker=" (required)" if prop_name in required else " (optional)"
                prop_type=prop_data.get("type", "any")
                prop_desc=prop_data.get("description", "")
                param_lines.append(f"    - `{prop_name}` ({prop_type}){req_marker}: {prop_desc}")

            params_text="\n".join(param_lines) if param_lines else "    - No parameters required."

            lines.append(
                f"\n- **`{tool.name}`**: {tool.description}\n"
                f"  Parameters:\n{params_text}"
            )
        return "\n".join(lines)

    def __iter__(self) -> Iterator[BaseAegisTool]:
        return iter(self._tools.values())

    def __len__(self) -> int:
        return len(self._tools)

    def __contains__(self, name: str) -> bool:
        return name in self._tools
