# 工具定义与实现文件
from ddgs import DDGS

# 工具定义列表
TOOLS = [
    {
        "name": "web_search",
        "description": "搜索互联网获取实时信息。当需要查询最新信息、新闻、技术文档、产品对比等需要联网查询的内容时使用此工具。",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "搜索关键词或问题，尽量使用精确的关键词"
                },
                "max_results": {
                    "type": "integer",
                    "description": "返回的最大结果数量，默认为5，最大为10",
                    "default": 5
                }
            },
            "required": ["query"]
        }
    }
]


def get_tools_description() -> str:
    """
    生成工具列表的文本描述，用于提示词中
    """
    descriptions = []
    for tool in TOOLS:
        params_desc = []
        for param_name, param_info in tool["parameters"]["properties"].items():
            required = "必填" if param_name in tool["parameters"].get("required", []) else "可选"
            default = f"，默认: {param_info.get('default')}" if 'default' in param_info else ""
            params_desc.append(f"    - {param_name} ({param_info['type']}, {required}{default}): {param_info['description']}")
        
        tool_desc = f"""工具名称: {tool['name']}
工具描述: {tool['description']}
参数:
{chr(10).join(params_desc)}"""
        descriptions.append(tool_desc)
    
    return "\n\n".join(descriptions)


def get_tool_by_name(name: str) -> dict | None:
    """
    根据工具名称获取工具定义
    """
    for tool in TOOLS:
        if tool["name"] == name:
            return tool
    return None


# ============== 工具实现 ==============

def execute_web_search(query: str, max_results: int = 5) -> dict:
    """
    执行网络搜索 - 使用 DuckDuckGo（免费，无需 API Key）
    
    Args:
        query: 搜索关键词
        max_results: 最大结果数量 (1-10)
    
    Returns:
        dict: 搜索结果
    """
    try:
        # 限制参数范围
        max_results = min(max(1, max_results), 10)
        
        # 使用 DuckDuckGo 搜索
        # region: wt-wt 表示全球无区域限制
        ddgs = DDGS()
        results = ddgs.text(
            query,  # 新版 ddgs 使用位置参数
            region="wt-wt",  # 全球无区域限制
            safesearch="moderate",
            max_results=max_results
        )
        
        # 转为列表（ddgs.text 返回生成器）
        results_list = list(results) if results else []
        
        # 格式化结果
        formatted_results = []
        for item in results_list:
            formatted_results.append({
                "title": item.get("title", ""),
                "url": item.get("href", ""),
                "content": item.get("body", "")
            })
        
        return {
            "success": True,
            "query": query,
            "results": formatted_results,
            "result_count": len(formatted_results)
        }
        
    except Exception as e:
        return {
            "success": False,
            "error": str(e),
            "query": query,
            "results": []
        }


def execute_tool(tool_name: str, tool_params: dict) -> dict:
    """
    工具执行路由器 - 根据工具名称调用对应的实现
    
    Args:
        tool_name: 工具名称
        tool_params: 工具参数
    
    Returns:
        dict: 工具执行结果
    """
    if tool_name == "web_search":
        return execute_web_search(
            query=tool_params.get("query", ""),
            max_results=tool_params.get("max_results", 5)
        )
    else:
        return {
            "success": False,
            "error": f"未知工具: {tool_name}"
        }


def format_search_result(result: dict) -> str:
    """
    将搜索结果格式化为可读文本
    """
    if not result.get("success"):
        return f"搜索失败: {result.get('error', '未知错误')}"
    
    output = []
    output.append(f"【搜索结果】关键词: {result.get('query', '')}，共 {result.get('result_count', 0)} 条")
    
    for i, item in enumerate(result.get("results", []), 1):
        output.append(f"\n{i}. {item['title']}")
        output.append(f"   链接: {item['url']}")
        content = item.get('content', '')
        if len(content) > 200:
            content = content[:200] + "..."
        output.append(f"   摘要: {content}")
    
    return "\n".join(output)
